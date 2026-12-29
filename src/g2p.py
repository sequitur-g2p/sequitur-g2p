"Deprecated alias of sequitur_g2p.g2p"

if __name__ == "__main__":
    from sequitur_g2p.g2p import cli

    cli()
else:
    from sequitur_g2p._compat import redirect

    redirect(__name__)
