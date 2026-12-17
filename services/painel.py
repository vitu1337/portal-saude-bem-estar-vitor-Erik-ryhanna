def resumo(timeline):
    return len({r["data_registro"][:10] for r in timeline})
