"""Exam boards: who writes and applies an exam ("banca"). Sources name theirs by slug (`ExamSource.board`); the
importer creates the board from this list. Add public-exam boards here as their exams are added (the admin
can also add and edit boards)."""

BOARDS: dict[str, tuple[str, str, str]] = {  # slug -> (name, full name, website)
    "sbc": ("SBC", "Sociedade Brasileira de Computação", "https://www.sbc.org.br/"),
    "ets": ("ETS", "Educational Testing Service", "https://www.ets.org/"),
    "fundatec": ("Fundatec", "Fundação Universidade-Empresa de Tecnologia e Ciências", "https://www.fundatec.org.br/"),
    "fgv": ("FGV", "Fundação Getulio Vargas", "https://conhecimento.fgv.br/concursos"),
    "cebraspe": ("Cebraspe", "Centro Brasileiro de Pesquisa em Avaliação e Seleção e de Promoção de Eventos",
                 "https://www.cebraspe.org.br/"),
    "fcc": ("FCC", "Fundação Carlos Chagas", "https://www.concursosfcc.com.br/"),
    "vunesp": ("Vunesp", "Fundação para o Vestibular da Universidade Estadual Paulista", "https://www.vunesp.com.br/"),
    "cesgranrio": ("Cesgranrio", "Fundação Cesgranrio", "https://www.cesgranrio.org.br/"),
}
