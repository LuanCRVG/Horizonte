"""Catálogo local de aparência das categorias, sem dependência da interface."""
import re

CATEGORY_ICONS = (
    ('tag', 'Etiqueta', 'categoria geral'),
    ('pill', 'Pílula', 'saúde remedio medicamento farmacia cápsula'),
    ('first_aid', 'Farmácia', 'saúde remedio medicamento socorro'),
    ('heart', 'Coração', 'saúde bem estar cuidados'),
    ('bench_press', 'Supino', 'academia musculação treino exercício esporte'),
    ('dumbbell', 'Halteres', 'academia musculação treino exercício esporte'),
    ('home', 'Casa', 'moradia aluguel condomínio'),
    ('cart', 'Mercado', 'compras alimentação supermercado'),
    ('utensils', 'Refeição', 'comida alimentação restaurante almoço jantar'),
    ('coffee', 'Café', 'lanche padaria alimentação'),
    ('car', 'Carro', 'transporte combustível gasolina seguro'),
    ('bus', 'Ônibus', 'transporte passagem viagem'),
    ('bike', 'Bicicleta', 'transporte esporte passeio'),
    ('plane', 'Avião', 'viagem férias passagem turismo'),
    ('book', 'Livro', 'estudo educação curso escola faculdade'),
    ('graduation', 'Formatura', 'estudo educação curso escola faculdade'),
    ('gamepad', 'Jogos', 'lazer diversão videogame'),
    ('music', 'Música', 'lazer assinatura show'),
    ('shopping_bag', 'Compras', 'loja presente produtos'),
    ('shirt', 'Roupas', 'vestuário compras moda'),
    ('paw', 'Pet', 'animal cachorro gato veterinário ração'),
    ('baby', 'Bebê', 'filho criança fralda família'),
    ('gift', 'Presente', 'aniversário doação festa'),
    ('phone', 'Celular', 'telefone comunicação plano'),
    ('wifi', 'Internet', 'comunicação assinatura rede'),
    ('bolt', 'Energia', 'luz eletricidade conta'),
    ('water', 'Água', 'saneamento conta limpeza'),
    ('tools', 'Manutenção', 'reparo oficina serviço ferramenta'),
    ('calendar', 'Calendário', 'assinatura mensalidade agenda'),
    ('wallet', 'Carteira', 'salário renda receita pagamento'),
    ('bank', 'Banco', 'taxa tarifa investimento juros'),
    ('briefcase', 'Trabalho', 'salário renda receita serviço negócio'),
)
ICON_LABELS = {key: label for key, label, _ in CATEGORY_ICONS}
DEFAULT_ICON = 'tag'
DEFAULT_COLOR = '#2563EB'
COLOR_PRESETS = (
    ('Azul', '#2563EB'), ('Verde', '#16A34A'), ('Vermelho', '#DC2626'),
    ('Roxo', '#9333EA'), ('Laranja', '#EA580C'), ('Rosa', '#DB2777'),
    ('Turquesa', '#0D9488'), ('Ciano', '#0891B2'), ('Índigo', '#4F46E5'),
    ('Violeta', '#7C3AED'), ('Dourado', '#CA8A04'), ('Coral', '#E11D48'),
    ('Verde-oliva', '#4D7C0F'), ('Marrom', '#92400E'), ('Cinza', '#64748B'),
    ('Grafite', '#334155'),
)


def validate_icon(value):
    if not isinstance(value,str) or value not in ICON_LABELS:
        raise ValueError('Escolha um dos ícones disponíveis para a categoria.')
    return value


def normalize_color(value):
    if not isinstance(value, str) or not re.fullmatch(r'#[0-9a-fA-F]{6}', value.strip()):
        raise ValueError('Escolha uma cor válida ou informe no formato #2563EB.')
    return value.strip().upper()
