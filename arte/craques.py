"""Os sete craques da equipe do armazém, desenhados em código (pixel art 18x30), sem usar imagem de ninguém.
Cada um é só tom de pele, cabelo e uniforme: camisa amarela com gola verde, calção azul, meião branco.
Goleiro (Taffarel) com camisa cinza e luvas. Gera b1..b7 com os mesmos nomes dos bonecos antigos:
b{n}-{baixo|esq|dir|cima}-{0,1,2} (18x30) e b{n}-{dir}-caixa (18x33)."""
import numpy as np

TINTA = (27, 27, 43)
AMARELO, AMARELO_E = (255, 216, 0), (214, 170, 0)
VERDE = (0, 150, 70)
AZUL, AZUL_E = (30, 80, 200), (20, 55, 150)
BRANCO, CINZA = (245, 245, 240), (215, 215, 210)
CHUTEIRA = (30, 30, 35)

# (nome, pele, pele sombra, cabelo, estilo de cabelo, camisa, camisa sombra)
CRAQUES = [
    ("Romário", (176, 120, 84), (146, 94, 64), (35, 25, 22), "curto", AMARELO, AMARELO_E),
    ("Bebeto", (120, 78, 54), (94, 58, 40), (25, 18, 16), "curto", AMARELO, AMARELO_E),
    ("Ronaldo", (190, 134, 96), (158, 106, 74), (35, 25, 22), "raspado", AMARELO, AMARELO_E),
    ("Ronaldinho", (130, 86, 58), (100, 64, 44), (30, 20, 18), "crespo", AMARELO, AMARELO_E),
    ("Pelé", (96, 62, 44), (74, 46, 34), (22, 16, 14), "curto", AMARELO, AMARELO_E),
    ("Marta", (140, 94, 66), (110, 72, 50), (34, 22, 20), "rabo", AMARELO, AMARELO_E),
    ("Taffarel", (214, 168, 132), (180, 136, 104), (60, 40, 30), "curto", (150, 160, 170), (112, 122, 134)),
]


class T:
    def __init__(self, w=18, h=30):
        self.a = np.zeros((h, w, 4), np.uint8)

    def r(self, x, y, w, h, c):
        for yy in range(y, y + h):
            for xx in range(x, x + w):
                if 0 <= yy < self.a.shape[0] and 0 <= xx < self.a.shape[1]:
                    self.a[yy, xx] = (*c, 255)

    def p(self, x, y, c):
        self.r(x, y, 1, 1, c)

    def contorno(self):
        al = self.a[..., 3] > 0
        out = al.copy()
        out[1:] |= al[:-1]
        out[:-1] |= al[1:]
        out[:, 1:] |= al[:, :-1]
        out[:, :-1] |= al[:, 1:]
        for y, x in zip(*np.where(out & ~al)):
            self.a[y, x] = (*TINTA, 255)


def craque(i, dire, passo, caixa=False):
    nome, pele, pele_e, cab, estilo, cam, cam_e = CRAQUES[i]
    goleiro = nome == "Taffarel"
    dy = 3 if caixa else 0
    t = T(18, 33 if caixa else 30)
    # pernas: passo 0/2 = uma perna à frente; 1 = parado
    lf = {0: (-1, 1), 1: (0, 0), 2: (1, -1)}[passo]  # variação de altura das pernas (esq, dir)
    costas = dire == "cima"
    lado = dire in ("esq", "dir")
    sgn = -1 if dire == "esq" else 1
    cx = 9
    corpo_x = 5 if not lado else 6
    corpo_w = 8 if not lado else 6
    # pernas e meiões
    for k, (px0, var) in enumerate([(corpo_x + 1, lf[0]), (corpo_x + corpo_w - 3, lf[1])]):
        if lado:
            px0 = cx - 2 + (k * 2 - 1) * var * 1
        yb = 23 + dy
        t.r(px0, yb, 2, 2, AZUL_E if k == 0 else AZUL)  # calção
        t.r(px0, yb + 2, 2, 4 - (1 if var > 0 else 0), BRANCO if k else CINZA)
        t.r(px0, yb + 3, 2, 1, VERDE)
        t.r(px0 - (0 if not lado else (1 if sgn > 0 else 0)), 28 + dy - (1 if var > 0 else 0) if not caixa else 28 + dy - (1 if var > 0 else 0), 3, 2, CHUTEIRA)
    # calção
    t.r(corpo_x, 20 + dy, corpo_w, 4, AZUL)
    t.r(corpo_x, 23 + dy, corpo_w, 1, AZUL_E)
    # camisa
    t.r(corpo_x, 12 + dy, corpo_w, 8, cam)
    t.r(corpo_x, 18 + dy, corpo_w, 2, cam_e)
    if goleiro:
        t.r(corpo_x + 1, 14 + dy, corpo_w - 2, 1, cam_e)
    else:
        t.r(corpo_x + 1, 12 + dy, corpo_w - 2, 1, VERDE)  # gola
    # braços
    if caixa:
        t.r(corpo_x - 1, 6 + dy, 2, 7, cam)
        t.r(corpo_x + corpo_w - 1, 6 + dy, 2, 7, cam)
        t.r(corpo_x - 1, 4 + dy, 2, 2, pele)
        t.r(corpo_x + corpo_w - 1, 4 + dy, 2, 2, pele)
    elif not lado:
        sw = {0: 1, 1: 0, 2: -1}[passo]
        t.r(corpo_x - 2, 12 + dy + max(0, sw), 2, 4, cam)
        t.r(corpo_x - 2, 16 + dy + max(0, sw), 2, 3, pele)
        t.r(corpo_x + corpo_w, 12 + dy + max(0, -sw), 2, 4, cam)
        t.r(corpo_x + corpo_w, 16 + dy + max(0, -sw), 2, 3, pele)
        if goleiro:
            t.r(corpo_x - 2, 18 + dy + max(0, sw), 2, 2, (240, 120, 40))
            t.r(corpo_x + corpo_w, 18 + dy + max(0, -sw), 2, 2, (240, 120, 40))
    else:
        sw = {0: 2, 1: 0, 2: -2}[passo]
        t.r(cx - 1 + sw, 13 + dy, 2, 4, cam)
        t.r(cx - 1 + sw, 17 + dy, 2, 3, pele)
    # cabeça
    hx = 5 if not lado else 5
    t.r(hx, 3 + dy, 8, 8, pele)
    t.r(hx, 9 + dy, 8, 2, pele_e)
    if costas:
        t.r(hx, 2 + dy, 8, 7, cab)
    else:
        if estilo == "raspado":
            t.r(hx + 1, 2 + dy, 6, 1, cab)
        elif estilo == "crespo":
            t.r(hx - 1, 1 + dy, 10, 4, cab)
            t.r(hx - 1, 5 + dy, 1, 3, cab)
            t.r(hx + 8, 5 + dy, 1, 3, cab)
            t.r(hx, 3 + dy, 8, 1, (240, 240, 235))  # faixa
        elif estilo == "rabo":
            t.r(hx, 2 + dy, 8, 3, cab)
            if lado:
                t.r(hx + (7 if sgn < 0 else -2), 4 + dy, 2, 6, cab)
            else:
                t.r(hx + 8, 4 + dy, 1, 5, cab)
        else:
            t.r(hx, 2 + dy, 8, 3, cab)
        if not lado:
            t.p(hx + 2, 6 + dy, TINTA)
            t.p(hx + 5, 6 + dy, TINTA)
            t.r(hx + 3, 9 + dy, 2, 1, (180, 80, 70))
            if nome == "Bebeto":
                t.r(hx + 2, 8 + dy, 4, 1, cab)
        else:
            ex = hx + (6 if sgn > 0 else 1)
            t.p(ex, 6 + dy, TINTA)
            if estilo != "raspado":
                t.r(hx + (0 if sgn > 0 else 6), 3 + dy, 2, 5, cab)
    # caixa em cima da cabeça
    if caixa:
        t.r(3, 0, 12, 6, (224, 176, 112))
        t.r(3, 5, 12, 1, (176, 120, 70))
        t.r(8, 0, 2, 6, (240, 210, 150))
    t.contorno()
    return t.a


def gerar():
    sp = {}
    for i in range(len(CRAQUES)):
        n = i + 1
        for d in ("baixo", "esq", "dir", "cima"):
            for f in range(3):
                sp[f"b{n}-{d}-{f}"] = craque(i, d, f)
            sp[f"b{n}-{d}-caixa"] = craque(i, d, 1, True)
    return sp


if __name__ == "__main__":
    from PIL import Image

    sp = gerar()
    W = 18 * 4 * 7 + 30
    im = Image.new("RGBA", (W, 30 * 4 + 40), (60, 140, 60, 255))
    for i in range(7):
        for k, d in enumerate(("baixo", "esq", "dir", "cima")):
            im.alpha_composite(Image.fromarray(sp[f"b{i + 1}-{d}-1"], "RGBA"), (i * 80 + k * 19, 0))
            im.alpha_composite(Image.fromarray(sp[f"b{i + 1}-{d}-0"], "RGBA"), (i * 80 + k * 19, 32))
            im.alpha_composite(Image.fromarray(sp[f"b{i + 1}-{d}-caixa"], "RGBA"), (i * 80 + k * 19, 64))
    im.resize((im.width * 3, im.height * 3), Image.NEAREST).save("/tmp/h/craques.png")
