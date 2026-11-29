"""Deterministic procedural material maps for organic asset authoring.

Headless NumPy API. Base color is sRGB; roughness, metallic and tangent
space normal maps are linear data. Texture coordinates repeat in both axes.
"""
from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class MaterialRecipe:
    kind: str = "fabric"
    seed: int = 42
    size: int = 256
    wear: float = 0.0
    relief: float = 0.015


@dataclass(frozen=True)
class MaterialMaps:
    base_color: np.ndarray
    roughness: np.ndarray
    metallic: np.ndarray
    height: np.ndarray
    normal: np.ndarray


def _check(recipe):
    if (not isinstance(recipe, MaterialRecipe)
            or recipe.kind not in ("skin", "fabric", "camouflage", "painted_metal")
            or type(recipe.seed) is not int or not 0 <= recipe.seed < 2**32
            or type(recipe.size) is not int or recipe.size not in (64,128,256,512,1024)
            or not np.isfinite(recipe.wear) or not 0 <= recipe.wear <= 1
            or not np.isfinite(recipe.relief) or not 0 <= recipe.relief <= .10):
        raise ValueError("invalid material recipe")


def _noise(rng, size, rows, cols):
    """Periodic smooth value noise sampled at texel centres."""
    grid = rng.random((rows, cols))
    y = (np.arange(size)+.5)*rows/size
    x = (np.arange(size)+.5)*cols/size
    iy, ix = np.floor(y).astype(int), np.floor(x).astype(int)
    fy, fx = y-iy, x-ix
    fy, fx = fy*fy*(3-2*fy), fx*fx*(3-2*fx)
    a = grid[iy[:,None],ix]
    b = grid[iy[:,None],(ix+1)%cols]
    c = grid[(iy+1)%rows, :][:,ix]
    d = grid[(iy+1)%rows, :][:,(ix+1)%cols]
    return ((1-fy[:,None])*((1-fx)*a+fx*b)
            + fy[:,None]*((1-fx)*c+fx*d))


def _srgb_to_linear(x):
    return np.where(x <= .04045, x/12.92, ((x+.055)/1.055)**2.4)


def _linear_to_srgb(x):
    x = np.clip(x,0,1)
    return np.where(x <= .0031308, 12.92*x, 1.055*x**(1/2.4)-.055)


def _u8(x):
    return np.rint(np.clip(x,0,1)*255).astype(np.uint8)


def normal_from_height(height, *, strength=.015):
    """Periodic central differences; tangent +Y points toward image top.

    Height is dimensionless. Strength scales slope per unit UV tile,
    not millimetres or physical normal displacement.
    """
    h = np.asarray(height,dtype=np.float64)
    if (h.ndim != 2 or min(h.shape,default=0)<2 or not np.isfinite(h).all()
            or np.any((h<0)|(h>1)) or not np.isfinite(strength) or not 0<=strength<=.10):
        raise ValueError("invalid height or normal strength")
    dx = (np.roll(h,-1,axis=1)-np.roll(h,1,axis=1))*h.shape[1]/2
    dy = (np.roll(h,-1,axis=0)-np.roll(h,1,axis=0))*h.shape[0]/2
    normal = np.stack((-strength*dx,strength*dy,np.ones_like(h)),axis=-1)
    normal /= np.linalg.norm(normal,axis=-1,keepdims=True)
    return _u8(normal*.5+.5)


def generate_material(recipe):
    """Generate repeatable color, roughness, metallic, height and normal maps."""
    _check(recipe)
    n = recipe.size
    rng = np.random.Generator(np.random.PCG64(recipe.seed))
    broad = _noise(rng,n,8,8)
    mid = _noise(rng,n,16,16)
    fine = _noise(rng,n,32,32)
    texel = (np.arange(n)+.5)/n
    x,y = np.meshgrid(texel,texel)
    weave = .5+.5*np.sin(2*np.pi*16*x)*np.sin(2*np.pi*16*y)
    height = .5+.12*(fine-.5)
    metallic = np.zeros((n,n))
    if recipe.kind == "skin":
        color = np.array([.69,.49,.38]) + (broad-.5)[...,None]*[.14,.12,.10]
        color += (fine-.5)[...,None]*[.045,.035,.035]
        roughness = .57+.16*(mid-.5)
        height += .08*(fine-.5)
    elif recipe.kind in ("fabric","camouflage"):
        if recipe.kind == "camouflage":
            pattern = .65*broad+.35*mid
            palette = np.array([[.17,.20,.11],[.29,.34,.19],[.44,.40,.25],[.23,.19,.13]])
            color = palette[np.digitize(pattern,[.37,.51,.65])]
        else:
            color = np.broadcast_to([.32,.36,.27],(n,n,3)).copy()
        color *= (.90+.20*weave)[...,None]
        roughness = .82+.10*(fine-.5)
        height += .15*(weave-.5)
    else:
        color = np.broadcast_to([.26,.29,.25],(n,n,3)).copy()
        roughness = .62+.10*(mid-.5)
        # A dielectric painted surface, with exposed metallic streaks.
        streak = _noise(rng,n,4,64)
        exposed = (streak > 1-.38*recipe.wear) & (broad > .43)
        color[exposed] = [.55,.57,.58]
        metallic[exposed] = 1
        roughness[exposed] = .34
        height[exposed] -= .06
    # Procedural dirt is a color layer, not baked lighting or AO.
    dirt = recipe.wear * .35 * np.clip((mid-.4)/.6,0,1)
    linear = _srgb_to_linear(color)
    linear = linear*(1-dirt[...,None])+_srgb_to_linear(np.array([.21,.17,.12]))*dirt[...,None]
    height = np.clip(height,0,1)
    return MaterialMaps(_u8(_linear_to_srgb(linear)),_u8(roughness),_u8(metallic),
                        height,normal_from_height(height,strength=recipe.relief))


def paint(maps, *, uv, radius, color, opacity=1., roughness=None, metallic=None):
    """Independent repeat-wrapped UV paint stroke with cubic falloff.

    UV origin bottom-left. Color is sRGB [0,1]; blending is in linear light.
    Roughness and metallic are optional scalar linear channels. Height and
    normal are copied unchanged, so this is not a displacement brush.
    """
    c = np.asarray(color,dtype=np.float64)
    p = np.asarray(uv,dtype=np.float64)
    if (c.shape!=(3,) or p.shape!=(2,) or not np.isfinite(c).all()
            or not np.isfinite(p).all() or np.any((c<0)|(c>1))
            or np.any((p<0)|(p>1)) or not np.isfinite(radius) or not 0<radius<=.5
            or not np.isfinite(opacity) or not 0<=opacity<=1):
        raise ValueError("invalid paint brush")
    for value in (roughness,metallic):
        if value is not None and (not np.isfinite(value) or not 0<=value<=1):
            raise ValueError("invalid material channel")
    h,w = maps.height.shape
    if (maps.base_color.shape!=(h,w,3) or maps.normal.shape!=(h,w,3)
            or maps.roughness.shape!=(h,w) or maps.metallic.shape!=(h,w)
            or any(a.dtype!=np.uint8 for a in
                   (maps.base_color,maps.normal,maps.roughness,maps.metallic))):
        raise ValueError("invalid material maps")
    x = (np.arange(w)+.5)/w
    y = 1-(np.arange(h)+.5)/h
    dx = (x-p[0]+.5)%1-.5
    dy = (y-p[1]+.5)%1-.5
    alpha = opacity*np.clip(1-(dx[None,:]**2+dy[:,None]**2)/radius**2,0,1)**3
    mask = alpha>0
    out = maps.base_color.copy()
    a = alpha[mask,None]
    out[mask] = _u8(_linear_to_srgb(_srgb_to_linear(out[mask]/255.)*(1-a)
                                  +_srgb_to_linear(c)*a))
    channels = []
    for src,target in ((maps.roughness,roughness),(maps.metallic,metallic)):
        dst = src.copy()
        if target is not None:
            dst[mask] = _u8(src[mask]/255.*(1-alpha[mask])+target*alpha[mask])
        channels.append(dst)
    return MaterialMaps(out,*channels,maps.height.copy(),maps.normal.copy())


def metallic_roughness_rgb(maps):
    """glTF-style channels: G=roughness, B=metallic; R=255, no AO baked."""
    return np.stack((np.full_like(maps.roughness,255),maps.roughness,maps.metallic),axis=-1)
