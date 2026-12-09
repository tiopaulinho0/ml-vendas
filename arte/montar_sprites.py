"""Monta o atlas de sprites do Armazém a partir das folhas em arte/sprites/.

As folhas vieram de um gerador de imagens: fundo branco e cada pixel da arte ampliado ~6-11x, com bordas
suaves. Aqui cada peça é separada (componente conectado sobre o fundo branco), reduzida ao tamanho real da arte
(amostra no centro de cada bloco, sem misturar cores) e o conjunto é reduzido a uma paleta curta.

Saída: web/public/estoque/img/atlas.png e atlas.json ({nome: [x, y, w, h]}).
Uso: python arte/montar_sprites.py   (precisa de pillow, numpy e scipy)
"""
import json
import os

import numpy as np
import craques
from PIL import Image
from scipy import ndimage

AQUI = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(AQUI, "sprites")
OUT = os.path.join(AQUI, "..", "web", "public", "estoque", "img")
BONECOS = ["boneco-1", "boneco-2", "boneco-3", "boneco-4", "boneco-5", "boneco-6"]
DIRS = ["baixo", "esq", "dir", "cima"]


def pecas(nome, minimo=400):
    """Recortes (y, x, h, w) de cada peça da folha + máscara da peça (com buracos brancos preenchidos)."""
    a = np.array(Image.open(os.path.join(SRC, nome + ".png")).convert("RGB")).astype(int)
    fundo = a.min(axis=2) > 235
    lab, _ = ndimage.label(~fundo)
    out = []
    for i, s in enumerate(ndimage.find_objects(lab), 1):
        h, w = s[0].stop - s[0].start, s[1].stop - s[1].start
        if h * w < minimo:
            continue
        m = ndimage.binary_fill_holes(lab[s] == i)
        out.append({"y": s[0].start, "x": s[1].start, "h": h, "w": w, "rgb": a[s], "m": m})
    return out


def linhas(ps, tol=40):
    """Agrupa peças em linhas (pelo topo) e ordena cada linha da esquerda para a direita."""
    ps = sorted(ps, key=lambda p: p["y"] + p["h"])
    rows = []
    for p in ps:
        base = p["y"] + p["h"]
        if rows and abs(rows[-1][0] - base) < tol:
            rows[-1][1].append(p)
        else:
            rows.append([base, [p]])
    return [sorted(r[1], key=lambda p: p["x"]) for r in rows]


def ladrilho(t):
    """Fecha as bordas do ladrilho para repetir sem emenda: a borda 0 copia a luz do rejunte (col. 16)
    e a borda 47 copia o rejunte (col. 15). Tudo opaco."""
    t = t.copy()
    t[:, 0] = t[:, 16]
    t[:, 47] = t[:, 15]
    t[0, :] = t[16, :]
    t[47, :] = t[15, :]
    t[..., 3] = 255
    return t


def reduzir(p, escala):
    """Amostra o centro de cada bloco de `escala` px. Devolve RGBA (h, w, 4) uint8."""
    w, h = max(1, round(p["w"] / escala)), max(1, round(p["h"] / escala))
    ys = ((np.arange(h) + 0.5) * p["h"] / h).astype(int)
    xs = ((np.arange(w) + 0.5) * p["w"] / w).astype(int)
    rgb = p["rgb"][ys][:, xs]
    # alfa: maioria da máscara no bloco (evita perder contornos finos)
    al = np.zeros((h, w), bool)
    for j in range(h):
        for i in range(w):
            y0, y1 = int(j * p["h"] / h), max(int(j * p["h"] / h) + 1, int((j + 1) * p["h"] / h))
            x0, x1 = int(i * p["w"] / w), max(int(i * p["w"] / w) + 1, int((i + 1) * p["w"] / w))
            al[j, i] = p["m"][y0:y1, x0:x1].mean() > 0.45
    # tira o halo branco da borda (sobra do fundo nas bordas suaves)
    for _ in range(2):
        borda = al & ~ndimage.binary_erosion(al, border_value=0)
        al &= ~(borda & (rgb.min(axis=2) > 200))
    img = np.zeros((h, w, 4), np.uint8)
    img[..., :3] = np.clip(rgb, 0, 255)
    img[..., 3] = al * 255
    return img


def prata(img):
    """Troca a madeira da estante por metal prateado (mantém o brilho, tira o laranja)."""
    img = img.copy()
    r, g, b = (img[..., k].astype(float) for k in range(3))
    mx, mn = np.maximum(np.maximum(r, g), b), np.minimum(np.minimum(r, g), b)
    quente = (mx - mn > 28) & (r >= g) & (g >= b) & (g > r * 0.5) & (img[..., 3] > 0)
    lum = 0.3 * r + 0.59 * g + 0.11 * b
    lum = np.clip((lum - 60) * 0.7 + 98, 0, 235)  # aço claro, sem estourar
    for k, f in enumerate((0.93, 0.98, 1.08)):
        img[..., k] = np.where(quente, np.clip(lum * f, 0, 255), img[..., k]).astype(np.uint8)
    return img


def main():
    os.makedirs(OUT, exist_ok=True)
    sprites = {}
    # bonecos: 4 linhas de 3 quadros (baixo, esquerda, direita, cima) + 1 linha carregando caixa (4 direções)
    for n, nome in enumerate(BONECOS, 1):
        ps = pecas(nome)
        alto = max(p["h"] for p in ps)
        rows = linhas([p for p in ps if p["h"] > alto * 0.5])  # ignora brilhos soltos
        assert len(rows) == 5, (nome, [len(r) for r in rows])
        esc = max(p["h"] for r in rows[:4] for p in r) / 30  # boneco andando = 30 px de altura
        for d, r in zip(DIRS, rows[:4]):
            assert len(r) == 3, (nome, d, len(r))
            for f, p in enumerate(r):
                sprites[f"b{n}-{d}-{f}"] = reduzir(p, esc)
        for d, p in zip(DIRS, rows[4]):
            sprites[f"b{n}-{d}-caixa"] = reduzir(p, esc)
    # estantes, caixas e etiquetas
    ps = pecas("estantes")
    faixa = lambda a, b: sorted([p for p in ps if a <= p["y"] + p["h"] / 2 < b], key=lambda p: p["x"])  # noqa: E731
    topo, caixas, etiquetas = faixa(0, 700), faixa(700, 1000), faixa(1000, 1200)
    esc = topo[0]["w"] / 18  # estante = 18 px de largura
    sprites["estante"] = prata(reduzir(topo[0], esc))
    sprites["estante-alerta"] = prata(reduzir(topo[1], esc))
    sprites["placa"] = reduzir(topo[2], esc)
    for i, p in enumerate(caixas):
        sprites[f"caixa-{i}"] = reduzir(p, p["w"] / 4)  # caixa = 4 px de largura (3 por prateleira)
    for i, p in enumerate(etiquetas):
        sprites[f"etiqueta-{i}"] = reduzir(p, p["w"] / 12)
    # equipe: os sete craques, desenhados em código (craques.py), no lugar dos bonecos antigos
    for k in [k for k in sprites if k[0] == "b" and k[1].isdigit()]:
        del sprites[k]
    sprites.update(craques.gerar())
    # piso e parede: quadrantes de 4x4; piso = 3x3 ladrilhos de 16 px, parede = 32x32
    q = linhas(pecas("piso-parede"), tol=80)
    for i, p in enumerate(q[0][:3]):
        sprites[f"piso-{i}"] = reduzir(p, p["w"] / 48)
    sprites["piso-rodape"] = reduzir(q[0][3], q[0][3]["w"] / 48)
    for i in range(3):
        sprites[f"piso-{i}"] = ladrilho(sprites[f"piso-{i}"])
    nomes = ["parede-topo", "parede", "parede-base", "parede-esq", "parede-dir", "canto-ne", "canto-no", "canto-so",
             "canto-dir-base", "canto2-ne", "canto2-no", "parede-madeira"]
    resto = [p for r in q[1:] for p in r]
    for nome, p in zip(nomes, resto):
        sprites[nome] = reduzir(p, p["w"] / 32)
        sprites[nome][..., 3] = 255  # parede é chão de mapa: sem furos nas bordas
    # empacota em linhas
    W, x, y, alt = 512, 0, 0, 0
    pos = {}
    for k, im in sprites.items():
        h, w = im.shape[:2]
        if x + w > W:
            x, y, alt = 0, y + alt + 1, 0
        pos[k] = [x, y, w, h]
        x += w + 1
        alt = max(alt, h)
    H = y + alt
    atlas = np.zeros((H, W, 4), np.uint8)
    for k, (x, y, w, h) in pos.items():
        atlas[y:y + h, x:x + w] = sprites[k]
    img = Image.fromarray(atlas, "RGBA")
    # paleta curta e coerente: 96 cores para tudo, sem pontilhado
    rgb = img.convert("RGB").quantize(160, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE).convert("RGB")
    out = Image.merge("RGBA", (*rgb.split(), img.split()[3]))
    out.save(os.path.join(OUT, "atlas.png"), optimize=True)
    with open(os.path.join(OUT, "atlas.json"), "w") as f:
        json.dump(pos, f, separators=(",", ":"))
    print(len(pos), "sprites", W, "x", H)


if __name__ == "__main__":
    main()
