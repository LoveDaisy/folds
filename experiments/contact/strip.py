"""Reduced inextensible developable strip with local rest curvature.

Only longitudinal hinge angles are free. Rail spacing and segment length are
constraints; the first segment removes rigid motions. No spatial shape target.
This constitutive benchmark does not replace or duplicate folds.energy.Sheet.
"""

from dataclasses import dataclass
import numpy as np


@dataclass(frozen=True)
class Strip:
    segments: int = 24
    length: float = 1.0
    width: float = 0.06
    bending: float = 0.01

    def __post_init__(self):
        if (
            self.segments < 4
            or not np.isfinite([self.length, self.width, self.bending]).all()
            or min(self.length, self.width, self.bending) <= 0
        ):
            raise ValueError("invalid strip")

    @property
    def h(self):
        return self.length / self.segments

    @property
    def X(self):
        return np.array(
            [
                (s, y)
                for s in np.linspace(0, self.length, self.segments + 1)
                for y in (-self.width / 2, self.width / 2)
            ]
        )

    @property
    def F(self):
        return np.array(
            [
                t
                for i in range(self.segments)
                for t in ((2 * i, 2 * i + 2, 2 * i + 3), (2 * i, 2 * i + 3, 2 * i + 1))
            ]
        )

    def positions(self, angles):
        a = np.r_[0.0, angles]
        if a.shape != (self.segments,) or not np.isfinite(a).all():
            raise ValueError("invalid angles")
        x = np.r_[0.0, np.cumsum(self.h * np.cos(a))]
        z = np.r_[0.0, np.cumsum(self.h * np.sin(a))]
        p = np.zeros((2 * (self.segments + 1), 3))
        p[:, 0] = np.repeat(x, 2)
        p[:, 2] = np.repeat(z, 2)
        p[:, 1] = self.X[:, 1]
        return p

    def pullback(self, angles, gradient):
        # Each segment rotation moves all downstream material vertices.
        g = gradient.reshape(-1, 2, 3).sum(1)
        tail = np.cumsum(g[::-1], axis=0)[::-1][1:]
        a = np.r_[0.0, angles]
        return (self.h * (-np.sin(a) * tail[:, 0] + np.cos(a) * tail[:, 2]))[1:]

    def elastic(self, angles, curvature):
        a = np.r_[0.0, angles]
        err = np.diff(a) - curvature * self.h
        energy = self.bending / (2 * self.h) * np.dot(err, err)
        g = np.zeros_like(a)
        g[:-1] -= self.bending / self.h * err
        g[1:] += self.bending / self.h * err
        return float(energy), g[1:]
