# SPDX-License-Identifier: Apache-2.0
import numpy as np
import pytest

from mentisphere_pipeline.mesh import enclosed_volume, is_closed, label_mesh

AFFINE = np.array([[2.0, 0, 0, -10], [0, 2.0, 0, -8], [0, 0, 2.0, 4], [0, 0, 0, 1]])
MIRRORED = np.array([[-2.0, 0, 0, 90], [0, 2.0, 0, -126], [0, 0, 2.0, -72], [0, 0, 0, 1]])


def winding(points, vertices, triangles):
    """Generalized winding number: 1 inside a closed outward mesh, 0 outside."""
    out = []
    for p in points:
        a, b, c = (vertices[triangles[:, i]] - p for i in range(3))
        la, lb, lc = (np.linalg.norm(x, axis=1) for x in (a, b, c))
        num = np.einsum("ij,ij->i", a, np.cross(b, c))
        den = (la * lb * lc + np.einsum("ij,ij->i", a, b) * lc + np.einsum("ij,ij->i", b, c) * la
               + np.einsum("ij,ij->i", c, a) * lb)
        out.append(np.arctan2(num, den).sum() / (2 * np.pi))
    return np.array(out)


def masks():
    one = np.zeros((3, 3, 3), bool)
    one[1, 1, 1] = True
    out = {"one voxel": one}
    for name, other in (("shared edge", (2, 2, 1)), ("other diagonal", (0, 2, 1)), ("shared corner", (2, 2, 2))):
        mask = one.copy()
        mask[other] = True
        out[name] = mask
    plate = np.zeros((6, 6, 3), bool)
    plate[1:5, 1:5, 1] = True
    out["one voxel thick plate"] = plate
    hollow = np.ones((5, 5, 5), bool)
    hollow[2, 2, 2] = False
    out["cavity"] = hollow
    checker = np.indices((4, 4, 4)).sum(axis=0) % 2 == 0
    out["checkerboard"] = checker
    for seed in range(3):
        out[f"random {seed}"] = np.random.default_rng(seed).random((6, 7, 5)) < 0.4
    return out


@pytest.mark.parametrize("name", list(masks()))
@pytest.mark.parametrize("affine", [AFFINE, MIRRORED], ids=["ras", "mirrored"])
def test_closed_outward_and_every_voxel_center_on_its_side(name, affine):
    mask = masks()[name]
    vertices, triangles = label_mesh(mask, affine)
    triangles = triangles.astype(np.int64)
    vertices = vertices.astype(np.float64)
    assert is_closed(triangles)
    assert enclosed_volume(vertices, triangles) > 0
    padded = np.pad(mask, 1)
    centers = (np.argwhere(np.ones_like(padded)) - 1) @ affine[:3, :3].T + affine[:3, 3]
    assert np.abs(winding(centers, vertices, triangles) - padded.ravel()).max() < 1e-6


@pytest.mark.parametrize("name", list(masks()))
def test_vertices_stay_within_one_voxel_of_the_boundary(name):
    mask = masks()[name]
    vertices, _ = label_mesh(mask, AFFINE)
    index = (vertices - AFFINE[:3, 3]) / 2.0
    voxels = np.argwhere(mask)
    nearest = np.array([np.abs(voxels - p).max(axis=1).min() for p in index])
    assert nearest.max() < 1.0  # in voxels, from a voxel center of the label


def test_volume_is_the_voxel_volume_and_the_surface_is_smoothed():
    grid = np.indices((11, 11, 11)) - 5
    ball = (grid**2).sum(axis=0) <= 16
    vertices, triangles = label_mesh(ball, AFFINE)
    assert enclosed_volume(vertices.astype(np.float64), triangles) == pytest.approx(ball.sum() * 8, rel=1e-3)
    radius = np.linalg.norm(vertices - (AFFINE[:3, :3] @ [5, 5, 5] + AFFINE[:3, 3]), axis=1)
    assert radius.std() < 0.3  # mm; the unsmoothed midpoints of this ball give 0.51


def test_amount_of_smoothing_is_unchanged():
    # A recorded value: the spread of the vertex radius of this ball, in mm. It is 0.20172 after
    # one smoothing iteration fewer, 0.20160 after one more and 0.29 after a single one.
    grid = np.indices((11, 11, 11)) - 5
    vertices, _ = label_mesh((grid**2).sum(axis=0) <= 16, AFFINE)
    radius = np.linalg.norm(vertices - (AFFINE[:3, :3] @ [5, 5, 5] + AFFINE[:3, 3]), axis=1)
    assert radius.std() == pytest.approx(0.201645, abs=2e-5)


def test_same_bytes_on_every_run():
    mask = masks()["random 0"]
    first, second = label_mesh(mask, AFFINE), label_mesh(mask.copy(), AFFINE)
    assert all(a.tobytes() == b.tobytes() for a, b in zip(first, second))


def test_an_open_mesh_is_not_closed():
    _, triangles = label_mesh(masks()["one voxel"], AFFINE)
    assert not is_closed(triangles[1:].astype(np.int64))


def test_empty_label_refused():
    with pytest.raises(ValueError, match="empty"):
        label_mesh(np.zeros((3, 3, 3), bool), AFFINE)
