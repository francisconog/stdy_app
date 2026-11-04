"""Everything specific to the Anki decks of true/false statements ("CERTO ou ERRADO"), as exported by Anki."""
import re

from ingest.sources.base import LabelingContext, Rights

NAME = "anki_cards"
TITLE = "Anki Card"
SECTIONS = {1: "Direito"}  # one block; the subject of each card comes from its sub-deck (deck labels)

# raw/<edition>/<deck>.apkg, one package per edition
PACKAGE = "*.apkg"

# note fields (by name, in the note type "00. APMN"): the area, the statement and its justification
AREA_FIELD = "Matéria"
STATEMENT_FIELD = "Assertiva"
ANSWER_FIELD = "Fundamentação"  # starts with the verdict: "CERTO." / "ERRADO." then the explanation

# verdict (first word of the justification) -> alternative; the app answers single choice questions
ALTERNATIVES = [{"letter": "A", "text": "Certo"}, {"letter": "B", "text": "Errado"}]
VERDICTS = {"CERTO": "A", "ERRADO": "B"}
VERDICT = re.compile(r"^\W*(\w+)\W*", re.UNICODE)
# the statement ends with the instruction, redundant with the alternatives
INSTRUCTION = re.compile(r"\s*\(?\bCERTO\s+ou\s+ERRADO\b[.?!)]*\s*$", re.IGNORECASE)

# sub-deck (last part of the deck name, spaces collapsed) -> taxonomy subject; field and course come from the
# taxonomy. Deck "CRIMINOLOGIA":
SUBJECTS = {
    "Conceito - Método, Objetos, Funções": "dir.crim.conceito",
    "Modelos Teóricos e Escolas da Criminologia": "dir.crim.escolas",
    "Teorias Criminológicas": "dir.crim.teorias",
    "Prevenção Criminal e Controle Social": "dir.crim.prevencao",
    "Modelos de Reação ao Crime": "dir.crim.reacao",
    "Ideologia e Sistema Penal": "dir.crim.ideologia",
    # deck "LEGISLAÇÃO PENAL EXTRAVAGANTE"
    "Crimes de Trânsito (CTB) - Lei nº 9.503/97": "dir.lpe.transito",
    "Lei de Proteção a Vítimas e Testemunhas - Lei nº 9.807/99": "dir.lpe.protecao_testemunhas",
    "Crimes Resultantes de Preconceito de Raça ou Cor - Lei 7.716/89": "dir.lpe.racismo",
    "Lei de Crimes Hediondos - Lei nº 8.072/90": "dir.lpe.hediondos",
    "Crimes Contra o Consumidor, a Ordem Econômica e Tributária - Leis nº 8.078/90 e 8.137/90": "dir.lpe.consumidor_tributario",
    "Lei de Tortura - Lei nº 9.455/97": "dir.lpe.tortura",
    "Crimes Contra a Propriedade Intelectual de Programa de Computador - Lei nº 9.609/98": "dir.lpe.software",
    "Lei de Lavagem de Dinheiro - Lei nº 9.613/98": "dir.lpe.lavagem",
    "Estatuto do Desarmamento - Lei nº 10.826/03": "dir.lpe.desarmamento",
    "Crimes Falimentares - Lei nº 11.101/05": "dir.lpe.falimentares",
    "Lei de Drogas - Lei nº 11.343/11": "dir.lpe.drogas",
    "Lei de Crimes Ambientais - Lei nº 9.605/98": "dir.lpe.ambientais",
    "Lei de Organizações Criminosas - Lei nº 12.850/13": "dir.lpe.orcrim",
    "Estatuto da Criança e do Adolescente - Lei nº 8.069/90": "dir.lpe.eca",
    "Crimes Contra o Sistema Financeiro - Lei nº 7.492/86": "dir.lpe.sistema_financeiro",
    "Crimes do Estatuto do Idoso - Lei nº 10.741/03": "dir.lpe.idoso",
    "Lei de Interceptação Telefônica - Lei nº 9.296/96": "dir.lpe.interceptacao",
    "Crimes do Estatuto da Pessoa com Deficiência - Lei nº 13.146/15": "dir.lpe.deficiencia",
    "Lei de Contravenções Penais - Decreto Lei nº 3.688/41": "dir.lpe.contravencoes",
    "Investigação Conduzida por Delegado de Polícia - Lei 12.830/13": "dir.lpe.delegado",
    "Marco Civil da Internet - Lei 12.965/2014": "dir.lpe.marco_civil",
    "Lei de Identificação Criminal - Lei nº 12.037/09": "dir.lpe.identificacao_criminal",
    "Crimes de Responsabilidade (Decreto-Lei nº 201/67, Lei nº 1.079/50 e Lei nº 8.176/91, e alterações)": "dir.lpe.responsabilidade",
    "Lei Henry Borel - Lei nº 14.344/22": "dir.lpe.henry_borel",
    "Crimes Eleitorais - Código Eleitoral": "dir.lpe.eleitorais",
    "Crimes Contra a Economia Popular - Lei n° 1.521/51": "dir.lpe.economia_popular",
    "Lei de Apresentação e Uso de Documentos de Identificação Pessoal - Lei n° 5.553/68": "dir.lpe.documentos_identificacao",
    "Lei de Terrorismo - Lei nº 13.260/16": "dir.lpe.terrorismo",
    "Lei de Prisão Temporária - Lei nº 7.960/89": "dir.lpe.prisao_temporaria",
    "Lei de Depoimento Especial - Lei nº 13.431/17": "dir.lpe.depoimento_especial",
    "Lei de Abuso de Autoridade - Lei nº 13.869/19": "dir.lpe.abuso_autoridade",
}

RIGHTS = Rights(
    status="restricted",
    holder="Amanda Palácio (@amandapalaciomn, Eu Versão Concurseira)",
    basis=("A commercial product: the author sells the deck, and its card template prints 'Todos os direitos "
           "reservados'. Imported with the author's permission for her own study in this app. Keep it private: "
           "showing it to other users would give away a paid product."),
    notice="© 2016 Amanda Palácio | Concursos Públicos. Todos os direitos reservados",
    url="https://www.euversaoconcurseira.com/",
)

LABELING = LabelingContext(
    description=("Anki decks of true/false statements (CERTO ou ERRADO) on law (Criminology, Special Criminal "
                 "Legislation), for Brazilian public service exams; each card already carries its subject (the "
                 "sub-deck)"),
    language="pt",
    section_names=SECTIONS,
)
