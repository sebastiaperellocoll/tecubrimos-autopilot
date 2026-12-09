from datetime import datetime, timezone

from tecubrimos import tokenstore


def test_sin_archivo_usa_el_secreto(tmp_path):
    assert tokenstore.load(tmp_path, "secreto-original") == "secreto-original"


def test_guarda_y_recupera_el_token_renovado(tmp_path):
    now = datetime(2026, 12, 15, 3, 17, tzinfo=timezone.utc)
    path = tokenstore.save(tmp_path, "secreto-original", "token-renovado", expires_in=60 * 86400, now=now)
    texto = path.read_text(encoding="utf-8")
    assert "token-renovado" not in texto            # nunca en claro
    assert tokenstore.load(tmp_path, "secreto-original") == "token-renovado"
    assert tokenstore.info(tmp_path)["caduca"].startswith("2027-02-13")


def test_si_cambias_el_secreto_manda_el_secreto(tmp_path):
    tokenstore.save(tmp_path, "secreto-viejo", "token-viejo", expires_in=86400)
    assert tokenstore.load(tmp_path, "secreto-nuevo") == "secreto-nuevo"


def test_archivo_danado_no_rompe_nada(tmp_path):
    (tmp_path / "state").mkdir()
    (tmp_path / "state" / "ig-token.enc").write_text("{basura", encoding="utf-8")
    assert tokenstore.load(tmp_path, "secreto") == "secreto"


def test_describe_token_no_revela_el_token():
    from tecubrimos.tokenstore import describe_token
    assert "solo números" in describe_token("1099775913023864")
    assert "usuario del sistema" in describe_token("EAAG" + "x" * 150)
    assert "Instagram" in describe_token("IGAA" + "y" * 150)
    assert "espacios o comillas" in describe_token('"IGAA' + "z" * 150 + '"')
    assert "vacío" in describe_token("")
    secreto = "IGAA" + "secretosecreto" * 10
    assert "secretosecreto" not in describe_token(secreto)
