"""立體地形圖：高山測站與雲霧帶的相對位置（示意）。

地形：內政部 20 m 網格數值地形模型（政府資料開放平臺，TWD97 二度分帶），原始檔放 repo 之外。
  python scripts/fig_terrain_3d.py crop  <dem_20m.tif> <dem80.npz>   裁出範圍並平均成 80 m
  python scripts/fig_terrain_3d.py draw  <dem80.npz>                  繪圖
雲是示意，不是某一晚的觀測：雲霧帶畫在海拔 1,500 到 2,500 m（Schulz et al., 2017），高雲的高度沒有照比例。
"""
import sys
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results" / "figures" / "fig_terrain_3d.png"
X0, X1, Y0, Y1 = 200000, 296000, 2576000, 2694000   # TWD97 TM2 (m)
WX0, WY0, WY1 = 214000, 2585000, 2687000   # 繪圖範圍，比裁出的地形小一些
VE = 3.5            # 垂直放大倍率
FOG = (1500, 2500)  # 雲霧帶的海拔範圍 (m)
# 標示線頂端的海拔 (m) 與標籤相對頂端的位移（像素）
TIP = {"玉山": 6600, "鹿林": 5400, "阿里山": 4300, "阿里山茶園": 2100, "合歡山": 5600, "昆陽": 4500, "梅峰": 3700}
OFF = {"玉山": (0, -10, "center"), "鹿林": (0, -10, "center"), "阿里山": (0, -10, "center"), "阿里山茶園": (0, -10, "center"),
       "合歡山": (0, -10, "center"), "昆陽": (40, 30, "left"), "梅峰": (-70, -10, "right")}
# 名稱, 緯度, 經度, 海拔 (m), 是否在示意的雲霧帶裡
STATIONS = [
    ("玉山", 23.48718, 120.95943, 3845, False),
    ("鹿林", 23.468688, 120.873288, 2862, False),
    ("阿里山", 23.508208, 120.813242, 2413, True),
    ("阿里山茶園", 23.47577, 120.7036, 1463, True),
    ("合歡山", 24.143442, 121.272547, 3402, False),
    ("昆陽", 24.121322, 121.273642, 3076, False),
    ("梅峰", 24.085272, 121.173572, 2165, True),
]


def tm2(lat, lon):
    """WGS84 經緯度轉 TWD97 二度分帶（中央經線 121°E）。"""
    a, f, k0, lon0, fe = 6378137.0, 1 / 298.257222101, 0.9999, np.radians(121), 250000.0
    e2 = f * (2 - f); ep2 = e2 / (1 - e2)
    p, l = np.radians(lat), np.radians(lon)
    N = a / np.sqrt(1 - e2 * np.sin(p) ** 2); T = np.tan(p) ** 2; C = ep2 * np.cos(p) ** 2; A = (l - lon0) * np.cos(p)
    M = a * ((1 - e2 / 4 - 3 * e2**2 / 64 - 5 * e2**3 / 256) * p - (3 * e2 / 8 + 3 * e2**2 / 32 + 45 * e2**3 / 1024) * np.sin(2 * p)
             + (15 * e2**2 / 256 + 45 * e2**3 / 1024) * np.sin(4 * p) - (35 * e2**3 / 3072) * np.sin(6 * p))
    x = fe + k0 * N * (A + (1 - T + C) * A**3 / 6 + (5 - 18 * T + T**2 + 72 * C - 58 * ep2) * A**5 / 120)
    y = k0 * (M + N * np.tan(p) * (A**2 / 2 + (5 - T + 9 * C + 4 * C**2) * A**4 / 24 + (61 - 58 * T + T**2 + 600 * C - 330 * ep2) * A**6 / 720))
    return x, y


def crop(src, dst):
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = None
    im = Image.open(src); ox, oy, s = 148320.0, 2801720.0, 20.0   # 來自 dem_20m.tfw
    a = np.asarray(im.crop((int((X0 - ox) / s), int((oy - Y1) / s), int((X1 - ox) / s), int((oy - Y0) / s))), dtype="float32")
    a = a[: a.shape[0] // 4 * 4, : a.shape[1] // 4 * 4]; a[a < -100] = np.nan
    b = np.nanmean(a.reshape(a.shape[0] // 4, 4, a.shape[1] // 4, 4), axis=(1, 3))
    np.savez_compressed(dst, z=b.astype("float32")); print(b.shape, np.nanmax(b))


def draw(npz, az=196.0, el=19.0, zoom=1.0):
    import pyvista as pv
    from scipy import ndimage as ndi
    import matplotlib; matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.colors import LinearSegmentedColormap
    plt.rcParams["font.family"] = ["Microsoft JhengHei", "DejaVu Sans"]

    z = np.load(npz)["z"][::-1].astype("float64")           # 第 0 列在南邊
    bad = ~np.isfinite(z)
    if bad.any():
        idx = ndi.distance_transform_edt(bad, return_distances=False, return_indices=True); z = z[tuple(idx)]
    step = 80.0; z = z[int((WY0 - Y0) / step): z.shape[0] - int((Y1 - WY1) / step), int((WX0 - X0) / step):]
    ny, nx = z.shape
    xs = WX0 + (np.arange(nx) + .5) * step; ys = WY0 + (np.arange(ny) + .5) * step
    XX, YY = np.meshgrid(xs, ys)
    land = pv.StructuredGrid(XX, YY, z * VE); land["elev"] = z.ravel(order="F")
    cmap = LinearSegmentedColormap.from_list("terrain_tw", [(0, "#3f7d45"), (.2, "#5f9650"), (.4, "#9aa862"), (.58, "#a58c62"), (.78, "#8a7767"), (1, "#6f6a68")])

    # 示意的雲霧帶：地面海拔落在 FOG 範圍內的山坡被雲罩住，雲頂略有起伏
    rng = np.random.default_rng(7)
    bump = ndi.gaussian_filter(rng.standard_normal(z.shape), 28); bump /= np.abs(bump).max()
    patch = ndi.gaussian_filter(rng.standard_normal(z.shape), 70); patch /= np.abs(patch).max()
    top = FOG[1] - 120 + 130 * bump
    zs = ndi.gaussian_filter(z, 6)
    inside = (zs > FOG[0] - 250) & (zs < top) & (patch > -0.22)
    for name, lat, lon, h, fog in STATIONS:
        if fog:
            sx, sy = tm2(lat, lon); inside |= (np.hypot(XX - sx, YY - sy) < 4500) & (zs < FOG[1])
    inside = ndi.gaussian_filter(inside.astype(float), 5) > 0.5
    ctop = np.maximum(top, z + 60)
    cloud = pv.StructuredGrid(XX, YY, ctop * VE); cloud["in"] = inside.ravel(order="F").astype(float)
    cloud = cloud.threshold(0.5, scalars="in").extract_surface().smooth(n_iter=60)

    # 示意的高雲：玉山上方一片
    yx, yy = tm2(23.48718, 120.95943)
    th = np.linspace(0, 2 * np.pi, 80); rr = np.linspace(0, 1, 14)
    R, T = np.meshgrid(rr, th)
    edge = 1 + .18 * np.sin(3 * T) + .1 * np.sin(5 * T + 1)
    hx = yx + 2000 + 11000 * R * edge * np.cos(T); hy = yy + 1000 + 7500 * R * edge * np.sin(T)
    high = pv.StructuredGrid(hx, hy, np.full_like(hx, 5000 * VE) + 300 * np.cos(R * np.pi / 2))

    pl = pv.Plotter(off_screen=True, window_size=(3200, 2000)); pl.set_background("white")
    pl.add_mesh(land, scalars="elev", cmap=cmap, clim=(0, 3900), smooth_shading=True, show_scalar_bar=False, ambient=.3, diffuse=.8, specular=0, lighting=True)
    pl.add_mesh(cloud, color="#f4f7fb", opacity=.62, smooth_shading=True, ambient=.8, diffuse=.25, specular=0)
    pl.add_mesh(high, color="#aebccd", opacity=.82, ambient=.95, diffuse=.05, specular=0)
    pts = []
    for name, lat, lon, h, fog in STATIONS:
        x, y = tm2(lat, lon); base = np.array([x, y, h * VE]); tip = np.array([x, y, TIP[name] * VE])
        pl.add_mesh(pv.Line(base, tip), color="#222222", line_width=5)
        pl.add_mesh(pv.Sphere(radius=700, center=base), color="#c0392b", ambient=.6)
        pts.append((name, h, fog, tip))
    ar = pv.Arrow(start=(X1 - 9000, WY0 + 9000, 600 * VE), direction=(0, 1, 0), scale=9000, tip_radius=.13, shaft_radius=.045)
    pl.add_mesh(ar, color="#222222", ambient=1)
    cx, cy = (WX0 + X1) / 2, (WY0 + WY1) / 2; d = 250000.0
    a, e = np.radians(az), np.radians(el)
    pl.camera.focal_point = (cx, cy - 3000, 2000 * VE)
    pl.camera.position = (cx + d * np.cos(e) * np.sin(a), cy + d * np.cos(e) * np.cos(a), 2000 * VE + d * np.sin(e))
    pl.camera.up = (0, 0, 1); pl.camera.view_angle = 22; pl.camera.zoom(zoom * .98)
    pl.remove_all_lights(); pl.add_light(pv.Light(position=(cx - 160000, cy - 40000, 170000), focal_point=(cx, cy, 0), intensity=1.0, light_type="scene light"))
    pl.render(); img = pl.screenshot(return_img=True)
    import vtk
    co = vtk.vtkCoordinate(); co.SetCoordinateSystemToWorld(); px = {}
    def scr(p):
        co.SetValue(*p); q = co.GetComputedDisplayValue(pl.renderer); return q[0], img.shape[0] - q[1]
    for name, h, fog, tip in pts: px[name] = scr(tip)
    hp = scr((yx + 2000, yy + 1000, 5000 * VE)); npx = scr((X1 - 9000, WY0 + 18000, 600 * VE))
    pl.close()

    # 裁掉四周空白後加中文標籤
    nonwhite = np.where((img[:, :, :3] < 250).any(axis=2)); r0, r1, c0, c1 = nonwhite[0].min(), nonwhite[0].max(), nonwhite[1].min(), nonwhite[1].max()
    r0 = max(0, min(r0, min(v for _, v in px.values()) - 110) - 25); r1 = min(img.shape[0], r1 + 70); c0 = max(0, c0 - 30); c1 = min(img.shape[1], c1 + 30)
    sub = img[r0:r1, c0:c1]
    fig = plt.figure(figsize=(sub.shape[1] / 300, sub.shape[0] / 300), dpi=300); ax = fig.add_axes([0, 0, 1, 1]); ax.imshow(sub); ax.axis("off")
    for name, h, fog, _ in pts:
        u, v = px[name][0] - c0, px[name][1] - r0
        txt = f"{name} {h:,} m"
        dx, dy, ha = OFF[name]
        ax.annotate(txt, (u, v), (u + dx, v + dy), ha=ha, va="bottom", fontsize=13, linespacing=1.15, color="#111111",
                    arrowprops=dict(arrowstyle="-", color="#222222", lw=.9, shrinkA=0, shrinkB=0),
                    bbox=dict(boxstyle="round,pad=.25", fc="white", ec="#c0392b" if not fog else "#555555", lw=.9))
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch
    ax.legend(handles=[Line2D([], [], marker="o", ls="", mfc="#e0392b", mec="none", ms=11, label="測站"),
                       Patch(fc="#f4f7fb", ec="#888888", lw=.6, label="雲霧帶（示意）"),
                       Patch(fc="#aebccd", ec="#888888", lw=.6, label="測站上方的雲（示意）")],
              loc="lower right", fontsize=12, frameon=True, framealpha=1, edgecolor="#888888", borderpad=.6)
    ax.text(npx[0] - c0, npx[1] - r0 - 8, "北", ha="center", va="bottom", fontsize=13, color="#111111")
    fig.savefig(OUT, dpi=300); plt.close(fig); print(OUT, sub.shape)


if __name__ == "__main__":
    if sys.argv[1] == "crop": crop(sys.argv[2], sys.argv[3])
    else: draw(sys.argv[2], *[float(v) for v in sys.argv[3:]])
