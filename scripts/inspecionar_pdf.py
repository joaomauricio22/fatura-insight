"""Diagnóstico de PDF de fatura: extrai texto, layout e coordenadas para inspeção.

Uso:
    python scripts/inspecionar_pdf.py dados/exemplos/nubank-2026-11.pdf --words
    python scripts/inspecionar_pdf.py dados/exemplos/itau-2026-10.pdf --senha-env ITAU_PDF_SENHA --words

Saída:
    dados/extraido/<slug>/pagina-XX.txt          texto simples
    dados/extraido/<slug>/pagina-XX-layout.txt   texto preservando colunas
    dados/extraido/<slug>/pagina-XX-palavras.csv palavras com coordenadas (opcional)
    dados/extraido/<slug>/resumo.json            metadados por página
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
from pathlib import Path

import pdfplumber

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover
    load_dotenv = None


def slugify(path: Path) -> str:
    return re.sub(r"[^a-z0-9]+", "-", path.stem.lower()).strip("-")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path)
    parser.add_argument("--outdir", type=Path, default=Path("dados/extraido"))
    parser.add_argument(
        "--words",
        action="store_true",
        help="Também exporta as palavras com coordenadas (CSV).",
    )
    parser.add_argument(
        "--senha-env",
        help="Nome da variável de ambiente contendo a senha do PDF (ex.: ITAU_PDF_SENHA).",
    )
    args = parser.parse_args()

    if load_dotenv is not None:
        load_dotenv(Path(__file__).resolve().parents[1] / ".env")

    senha = None
    if args.senha_env:
        senha = os.environ.get(args.senha_env)
        if not senha:
            raise SystemExit(f"Variável de ambiente não encontrada: {args.senha_env}")

    if not args.pdf.is_file():
        raise SystemExit(f"Arquivo não encontrado: {args.pdf}")

    slug = slugify(args.pdf)
    outdir = args.outdir / slug
    outdir.mkdir(parents=True, exist_ok=True)

    meta: dict = {"arquivo": str(args.pdf), "slug": slug, "paginas": []}

    with pdfplumber.open(args.pdf, password=senha or "") as pdf:
        for numero, page in enumerate(pdf.pages, start=1):
            texto = page.extract_text() or ""
            layout = page.extract_text(layout=True) or ""

            (outdir / f"pagina-{numero:02d}.txt").write_text(texto, encoding="utf-8")
            (outdir / f"pagina-{numero:02d}-layout.txt").write_text(
                layout, encoding="utf-8"
            )

            info = {
                "pagina": numero,
                "largura": round(page.width, 1),
                "altura": round(page.height, 1),
                "caracteres": len(texto),
                "linhas": texto.count("\n") + 1 if texto else 0,
                "tem_texto": bool(texto.strip()),
            }

            if args.words:
                words = page.extract_words()
                csv_path = outdir / f"pagina-{numero:02d}-palavras.csv"
                with csv_path.open("w", encoding="utf-8", newline="") as fh:
                    writer = csv.writer(fh, delimiter=";")
                    writer.writerow(["texto", "x0", "x1", "top", "bottom"])
                    for word in words:
                        writer.writerow(
                            [
                                word["text"],
                                round(word["x0"], 1),
                                round(word["x1"], 1),
                                round(word["top"], 1),
                                round(word["bottom"], 1),
                            ]
                        )
                info["palavras"] = len(words)

            meta["paginas"].append(info)

    (outdir / "resumo.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print(f"PDF: {args.pdf}")
    print(f"Saída: {outdir}")
    for pagina in meta["paginas"]:
        print(
            f"  pág. {pagina['pagina']:02d}: "
            f"{pagina['caracteres']:5d} chars, "
            f"{pagina['linhas']:3d} linhas, "
            f"texto={pagina['tem_texto']}"
        )


if __name__ == "__main__":
    main()
