# SPDX-License-Identifier: Apache-2.0
"""Closed, smooth meshes of voxel labels.

Marching tetrahedra on the lattice of voxel centers (each cube of eight centers is split
into six tetrahedra around its main diagonal). Every mesh vertex lies on a lattice edge
from a voxel inside the label to a voxel outside it, and smoothing only slides it along
that edge, at least EDGE_MARGIN of the edge away from either end. The mesh therefore keeps
every voxel center of the label inside and every other voxel center outside, whatever the
smoothing does, so no part of a label can vanish or move past a voxel center. The surface
is closed and does not intersect itself.
"""

from __future__ import annotations

import itertools

import numpy as np

SMOOTH_ITERATIONS = 10
EDGE_MARGIN = 0.1  # fraction of a lattice edge a vertex stays away from either voxel center
_BISECTIONS = 40


def _tetrahedra() -> list[np.ndarray]:
    """The corners (4 x 3, offsets in a unit cube) of the six tetrahedra of one cube."""
    out = []
    for axes in itertools.permutations(range(3)):
        corners = [np.zeros(3, dtype=np.int64)]
        for axis in axes:
            step = corners[-1].copy()
            step[axis] = 1
            corners.append(step)
        out.append(np.array(corners))
    return out


def _case_triangles(corners: np.ndarray, case: int) -> list[list[tuple[int, int]]]:
    """Triangles of one tetrahedron whose inside corners are the bits of `case` (1..14).

    A triangle is three edges (inside corner, outside corner), ordered so that its normal
    points from the inside corners to the outside corners.
    """
    inside = [i for i in range(4) if case >> i & 1]
    outside = [i for i in range(4) if not case >> i & 1]
    if len(inside) == 1:
        triangles = [[(inside[0], o) for o in outside]]
    elif len(outside) == 1:
        triangles = [[(i, outside[0]) for i in inside]]
    else:
        (a, b), (x, y) = inside, outside
        triangles = [[(a, x), (a, y), (b, y)], [(a, x), (b, y), (b, x)]]
    outward = corners[outside].mean(axis=0) - corners[inside].mean(axis=0)
    for tri in triangles:
        p, q, r = (corners[i] + corners[j] for i, j in tri)
        if np.dot(np.cross(q - p, r - p), outward) < 0:
            tri[1], tri[2] = tri[2], tri[1]
    return triangles


def _lattice_surface(mask: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(inside end, outside end) of the lattice edge of every vertex, and the triangles.

    Ends are voxel indices of `mask`; they may be -1 or one past the end (the padding).
    """
    padded = np.pad(mask, 1)
    shape = np.array(padded.shape)
    flat = padded.ravel()
    strides = np.array([shape[1] * shape[2], shape[2], 1])
    offsets = np.array(list(itertools.product((0, 1), repeat=3)))
    cubes = np.unique((np.argwhere(padded)[:, None, :] - offsets[None]).reshape(-1, 3), axis=0)
    cubes = cubes[((cubes >= 0) & (cubes < shape - 1)).all(axis=1)] @ strides
    triangles = []
    for corners in _tetrahedra():
        nodes = cubes[:, None] + (corners @ strides)[None]
        case = (flat[nodes] * (1 << np.arange(4))).sum(axis=1)
        for k in range(1, 15):
            selected = nodes[case == k]
            if len(selected):
                for tri in _case_triangles(corners, k):
                    triangles.append(np.stack(
                        [np.stack([selected[:, i], selected[:, j]], axis=1) for i, j in tri], axis=1))
    ends = np.concatenate(triangles)  # triangle x corner x (inside node, outside node)
    keys = ends[..., 0] * flat.size + ends[..., 1]
    unique, inverse = np.unique(keys, return_inverse=True)
    a = np.stack(np.unravel_index(unique // flat.size, padded.shape), axis=1) - 1.0
    b = np.stack(np.unravel_index(unique % flat.size, padded.shape), axis=1) - 1.0
    return a, b, inverse.reshape(-1, 3)


def enclosed_volume(vertices: np.ndarray, triangles: np.ndarray) -> float:
    """Signed volume of a closed mesh; positive when the triangles face outward."""
    t = vertices[triangles] - vertices.mean(axis=0)
    return float(np.einsum("ij,ij->i", t[:, 0], np.cross(t[:, 1], t[:, 2])).sum() / 6.0)


def is_closed(triangles: np.ndarray) -> bool:
    """True when every edge is used once in each direction (closed, consistently oriented)."""
    edges = np.concatenate([triangles[:, [0, 1]], triangles[:, [1, 2]], triangles[:, [2, 0]]]).astype(np.int64)
    n = int(edges.max()) + 1
    forward = np.sort(edges[:, 0] * n + edges[:, 1])
    backward = np.sort(edges[:, 1] * n + edges[:, 0])
    return bool(np.unique(forward).size == forward.size and np.array_equal(forward, backward))


def label_mesh(mask: np.ndarray, affine: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Mesh of the true voxels of `mask`: (vertices in the space of `affine`, triangles).

    Laplacian smoothing restricted to the lattice edges, then one shift of all vertices along
    their edges (within EDGE_MARGIN) that brings the enclosed volume back to the voxel volume.
    """
    mask = np.asarray(mask, dtype=bool)
    voxels = np.argwhere(mask)
    if not len(voxels):
        raise ValueError("cannot mesh an empty label")
    low, high = voxels.min(axis=0), voxels.max(axis=0) + 1
    a, b, triangles = _lattice_surface(mask[tuple(slice(i, j) for i, j in zip(low, high))])
    edge = b - a
    length2 = (edge * edge).sum(axis=1)
    pairs = np.concatenate([triangles[:, [0, 1]], triangles[:, [1, 2]], triangles[:, [2, 0]]])
    degree = np.bincount(pairs[:, 0], minlength=len(a))
    t = np.full(len(a), 0.5)  # position on the edge, 0 at the inside voxel center
    for _ in range(SMOOTH_ITERATIONS):
        points = a + t[:, None] * edge
        mean = np.stack([np.bincount(pairs[:, 0], weights=points[pairs[:, 1], k], minlength=len(a))
                         for k in range(3)], axis=1) / degree[:, None]
        t = np.clip(((mean - a) * edge).sum(axis=1) / length2, EDGE_MARGIN, 1 - EDGE_MARGIN)

    def shifted(offset: float) -> np.ndarray:
        return a + np.clip(t + offset, EDGE_MARGIN, 1 - EDGE_MARGIN)[:, None] * edge

    smallest, largest = -1.0, 1.0
    for _ in range(_BISECTIONS):
        offset = (smallest + largest) / 2
        if enclosed_volume(shifted(offset), triangles) < len(voxels):
            smallest = offset
        else:
            largest = offset
    index = shifted((smallest + largest) / 2) + low
    affine = np.asarray(affine, dtype=np.float64)
    vertices = index @ affine[:3, :3].T + affine[:3, 3]
    if np.linalg.det(affine[:3, :3]) < 0:  # a mirrored grid turns the triangles inside out
        triangles = triangles[:, [0, 2, 1]]
    return vertices.astype("<f4"), triangles.astype("<u4")
