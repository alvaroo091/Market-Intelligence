# Market Intelligence - Comparador de Preços

Script Python para comparar preços de um produto em múltiplos sites de e-commerce.

Requisitos
- Python 3.8+
- Instalar dependências:

```bash
pip install -r requirements.txt
```

Uso

```bash
python market_intelligence.py --urls https://exemplo.com/prod1 https://outro.com/prod2 --output resultado.csv
```

Ou forneça um arquivo com URLs, uma por linha:

```bash
python market_intelligence.py --urls-file produtos.txt --output resultado.csv
```

O script:
- busca cada URL usando `requests` com User-Agent rotativo
- tenta detectar nome e preço com heurísticas de seletores
- limpa o preço para `float`
- calcula média, menor preço e sugere um preço 2% abaixo do menor
- salva relatório em CSV e imprime um dashboard no terminal (usa `rich` quando disponível)

Observações
- Se o preço não for detectado, verifique se o seletor do site mudou: atualize `price_selectors` em `market_intelligence.py`.
- Para sites com proteção dinâmica, considere usar Selenium (comentado nas dependências).
