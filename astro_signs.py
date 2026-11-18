#!/usr/bin/env python3
"""QG — texto dos planetas: o que cada um significa e o que faz em cada signo.

Fonte única do que aparece na aba Trânsitos (e do que o relatório pode usar).
Nada aqui calcula posição: o `astro.py` faz isso; aqui é só leitura/linguagem.
"""

from __future__ import annotations

SIGNS = ["Áries", "Touro", "Gêmeos", "Câncer", "Leão", "Virgem", "Libra",
         "Escorpião", "Sagitário", "Capricórnio", "Aquário", "Peixes"]

ELEMENT = {
    "Áries": "fogo", "Leão": "fogo", "Sagitário": "fogo",
    "Touro": "terra", "Virgem": "terra", "Capricórnio": "terra",
    "Gêmeos": "ar", "Libra": "ar", "Aquário": "ar",
    "Câncer": "água", "Escorpião": "água", "Peixes": "água",
}

# nome → (glifo, cor, "o que é", "quanto tempo fica em cada signo")
PLANETS = {
    "Sol": ("☉", "#ffcf4a", "identidade, vitalidade, o que você é sem esforço", "~1 mês"),
    "Lua": ("☾", "#d9dee6", "emoção, corpo, casa — o que te acalma", "2,5 dias"),
    "Mercúrio": ("☿", "#b9c2cc", "ideias, comunicação, o jeito de pensar", "~3 semanas"),
    "Vênus": ("♀", "#f3d9b1", "afeto, prazer, dinheiro, o que você acha bonito", "~4 semanas"),
    "Marte": ("♂", "#e0603f", "ação, desejo, atrito — como você ataca o dia", "~6 semanas"),
    "Júpiter": ("♃", "#d99a5b", "expansão, fé, oportunidade — onde tudo cresce", "~1 ano"),
    "Saturno": ("♄", "#d8c08a", "limite, tempo, cobrança — o que exige maturidade", "~2,5 anos"),
    "Urano": ("♅", "#7fe3e8", "virada, ruptura, insônia — o que quebra o roteiro", "~7 anos"),
    "Netuno": ("♆", "#6a8cff", "névoa, intuição, dissolução — onde não há contorno", "~14 anos"),
    "Plutão": ("♇", "#b18cd9", "poder, transformação — o que morre e renasce", "12–20 anos"),
}

# planetas na ordem em que aparecem na tela (do rápido ao lento)
ORDER = ["Sol", "Lua", "Mercúrio", "Vênus", "Marte", "Júpiter", "Saturno",
         "Urano", "Netuno", "Plutão"]

TEXTS = {
    "Sol": {
        "Áries": "identidade no impulso: começa antes de saber como",
        "Touro": "identidade no concreto: corpo, conforto, constância",
        "Gêmeos": "identidade na conversa e na curiosidade sem fim",
        "Câncer": "identidade no cuidado e no pertencimento",
        "Leão": "identidade no brilho: palco, orgulho, generosidade",
        "Virgem": "identidade no serviço e no detalhe bem feito",
        "Libra": "identidade no outro: parceria, estética, acordo",
        "Escorpião": "identidade na intensidade e no que não se mostra",
        "Sagitário": "identidade na busca: horizonte, fé, liberdade",
        "Capricórnio": "identidade no construir devagar e durar",
        "Aquário": "identidade no coletivo e no que destoa",
        "Peixes": "identidade na dissolução: arte, compaixão, fé",
    },
    "Lua": {
        "Áries": "reage na hora; precisa queimar energia pra acalmar",
        "Touro": "acalma com comida, pele, rotina e nenhuma pressa",
        "Gêmeos": "acalma falando; a emoção passa pelo pensamento",
        "Câncer": "acalma em casa, com quem é de dentro",
        "Leão": "acalma sendo vista; carinho com um pouco de teatro",
        "Virgem": "acalma organizando; corpo pede rotina e digestão leve",
        "Libra": "acalma em companhia; conflito tira o chão",
        "Escorpião": "sente fundo e não esquece; pede sigilo, não conselho",
        "Sagitário": "acalma em movimento; confinamento adoece",
        "Capricórnio": "sente com contenção; cansaço vira frieza",
        "Aquário": "sente de longe; precisa de ar e de amigos",
        "Peixes": "sente tudo; pede silêncio, água, arte e sono",
    },
    "Mercúrio": {
        "Áries": "fala antes de pensar; decide rápido e revisa depois",
        "Touro": "pensa devagar e não muda de ideia fácil",
        "Gêmeos": "pensa em voz alta, várias abas abertas",
        "Câncer": "pensa pela memória e pelo que sente",
        "Leão": "pensa em narrativa; fala pra convencer",
        "Virgem": "pensa por detalhe e lista; acha o erro",
        "Libra": "pensa comparando; decide junto com o outro",
        "Escorpião": "pensa por baixo: pesquisa, desconfia, vai fundo",
        "Sagitário": "pensa por conceito; promete grande, detalhe depois",
        "Capricórnio": "pensa por plano; fala o essencial",
        "Aquário": "pensa fora da caixa — e um pouco fora do afeto",
        "Peixes": "pensa por imagem; entende sem conseguir explicar",
    },
    "Vênus": {
        "Áries": "gosta do começo: conquista, tesão no novo",
        "Touro": "gosta do corpo e do conforto: toque, comida, estabilidade",
        "Gêmeos": "gosta de conversa; paquera é troca de ideia",
        "Câncer": "gosta de cuidado e de intimidade segura",
        "Leão": "gosta de ser escolhida em público",
        "Virgem": "gosta em atos: o detalhe é o carinho",
        "Libra": "gosta de par: estética, gentileza, acordo",
        "Escorpião": "gosta inteira ou não gosta: desejo e fusão",
        "Sagitário": "gosta de liberdade; amor sem gaiola",
        "Capricórnio": "gosta com tempo: lealdade e construção",
        "Aquário": "gosta de amizade primeiro; espaço também é afeto",
        "Peixes": "gosta sem borda: entrega, fantasia, compaixão",
    },
    "Marte": {
        "Áries": "age primeiro; energia crua e direta",
        "Touro": "age devagar e com teimosia; briga por território",
        "Gêmeos": "age falando; guerreia com palavra",
        "Câncer": "age na defesa: casa, família, proteção",
        "Leão": "age pra ser visto; drama dá combustível",
        "Virgem": "age no detalhe; produtividade e crítica",
        "Libra": "age negociando; evita briga até explodir",
        "Escorpião": "age no silêncio: estratégia e intensidade",
        "Sagitário": "age por causa; gosta da aventura e do debate",
        "Capricórnio": "age por meta; resistência longa",
        "Aquário": "age pelo grupo: rebeldia organizada",
        "Peixes": "age por impulso difuso; cansa fácil, sente muito",
    },
    "Júpiter": {
        "Áries": "expande por coragem: começo de tudo",
        "Touro": "expande no concreto: dinheiro, terra, prazer",
        "Gêmeos": "expande por informação: cursos, conversas, ideias",
        "Câncer": "expande pelo cuidado: casa, família, acolhimento",
        "Leão": "expande pelo brilho: criar, aparecer, ensinar",
        "Virgem": "expande pelo método: trabalho bem feito",
        "Libra": "expande pelo par: acordo, estética, sociedade",
        "Escorpião": "expande pelo fundo: pesquisa, poder, intimidade",
        "Sagitário": "expande pelo horizonte: viagem, fé, estudo",
        "Capricórnio": "expande pela estrutura: carreira, autoridade",
        "Aquário": "expande pelo coletivo: rede, causa, futuro",
        "Peixes": "expande pela fé: arte, compaixão, entrega",
    },
    "Saturno": {
        "Áries": "cobra coragem: agir sem garantia",
        "Touro": "cobra segurança material: dinheiro e valor próprio",
        "Gêmeos": "cobra clareza: dizer o que pensa e estudar de verdade",
        "Câncer": "cobra maturidade emocional e casa própria",
        "Leão": "cobra autoria: brilhar pelo trabalho, não pelo aplauso",
        "Virgem": "cobra rigor: saúde, rotina, ofício",
        "Libra": "cobra compromisso: parceria com contrato",
        "Escorpião": "cobra desapego: soltar controle e segredo",
        "Sagitário": "cobra ética: fé com pé no chão",
        "Capricórnio": "cobra responsabilidade: construir e sustentar",
        "Aquário": "cobra pertencimento: causa com compromisso",
        "Peixes": "cobra limite: onde você termina e o outro começa",
    },
    "Urano": {
        "Áries": "virada por impulso: rompe e começa de novo",
        "Touro": "virada no dinheiro e no corpo: o que era seguro muda",
        "Gêmeos": "virada na fala e nos dados: outra forma de comunicar",
        "Câncer": "virada na casa e na família: sair do lugar conhecido",
        "Leão": "virada na expressão: assume o que escondia",
        "Virgem": "virada no trabalho e na saúde: rotina reinventada",
        "Libra": "virada nas relações: novos acordos, outros formatos",
        "Escorpião": "virada profunda: crise que reorganiza tudo",
        "Sagitário": "virada de crença: muda o mapa do mundo",
        "Capricórnio": "virada na estrutura: carreira e autoridade em obra",
        "Aquário": "virada no coletivo: tecnologia, rede, futuro",
        "Peixes": "virada no invisível: sonho, fé, arte, vício",
    },
    "Netuno": {
        "Áries": "névoa no impulso: age sem ver direito",
        "Touro": "névoa no valor: dinheiro escorre, prazer anestesia",
        "Gêmeos": "névoa na palavra: confusão, poesia, mentira branca",
        "Câncer": "névoa na casa: saudade e cuidado que se perdem",
        "Leão": "névoa no brilho: idealiza o palco e a si",
        "Virgem": "névoa no corpo: sintoma sem causa clara",
        "Libra": "névoa no par: idealização e desencanto",
        "Escorpião": "névoa no fundo: intuição forte, paranóia perto",
        "Sagitário": "névoa na fé: misticismo e promessa grande",
        "Capricórnio": "névoa na meta: carreira dissolvida, vocação artística",
        "Aquário": "névoa no coletivo: sonho de mundo melhor",
        "Peixes": "névoa total: arte, compaixão, fuga",
    },
    "Plutão": {
        "Áries": "poder no começo: nasce outra versão de você",
        "Touro": "poder no dinheiro e no corpo: posses em transformação",
        "Gêmeos": "poder na palavra: informação como arma",
        "Câncer": "poder na raiz: família e casa refeitas",
        "Leão": "poder na autoria: cria sem pedir licença",
        "Virgem": "poder no ofício: saúde e trabalho em reconstrução",
        "Libra": "poder no par: relações que redefinem",
        "Escorpião": "poder no fundo: morte simbólica e renascimento",
        "Sagitário": "poder na crença: verdade que derruba dogma",
        "Capricórnio": "poder na estrutura: instituições e carreira em obra",
        "Aquário": "poder no coletivo: tecnologia e redes mudam o jogo",
        "Peixes": "poder no invisível: entrega, fim de ciclo, fé",
    },
}


def planet_payload(name: str, sign: str, deg: float, retro: bool) -> dict:
    glyph, color, meaning, cycle = PLANETS.get(name, ("•", "#a3b0ad", "", ""))
    text = (TEXTS.get(name) or {}).get(sign, "")
    return {
        "name": name, "glyph": glyph, "color": color, "meaning": meaning,
        "cycle": cycle, "sign": sign, "element": ELEMENT.get(sign, ""),
        "deg": round(float(deg), 2),
        "deg_str": f"{int(deg)}°{int(round((deg % 1) * 60)):02d}'",
        "retro": bool(retro), "text": text,
        "all": [{"sign": s, "text": (TEXTS.get(name) or {}).get(s, "")}
                for s in SIGNS],
    }
