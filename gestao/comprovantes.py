def tipo_comprovante(arquivo):
    assinatura = arquivo.read(8)
    arquivo.seek(0)
    for prefixo, tipo in (
        (b'%PDF-', 'application/pdf'),
        (b'\xff\xd8\xff', 'image/jpeg'),
        (b'\x89PNG\r\n\x1a\n', 'image/png'),
    ):
        if assinatura.startswith(prefixo):
            return tipo
    return None
