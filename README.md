# CortaCena AI

Gera de 5 a 10 cortes verticais (1080x1920, H.264/AAC) de 30–60 s a partir de um episódio, com legendas em português embutidas. Tudo roda localmente; nada é enviado a serviços externos.

## Requisitos
- Windows, Python 3.10+ (testado em 3.14)
- ~2 GB livres para o modelo Whisper + o dobro do tamanho do episódio
- FFmpeg: usa o `ffmpeg` do PATH ou, se ausente, o binário do pacote `imageio-ffmpeg` (já inclui libass)

## Instalação
```bash
pip install -r requirements.txt
```
A transcrição usa **faster-whisper** (implementação CTranslate2 dos modelos OpenAI Whisper), pois o pacote `openai-whisper` depende de PyTorch, sem wheels para Python 3.14. O modelo é baixado na primeira execução (`small` ≈ 500 MB).

## Uso
```bash
python app.py
```
Abre http://127.0.0.1:5000. Escolha um arquivo de `input/` (ou envie um MP4/MKV/MOV), selecione modelo (`tiny` para testes rápidos, `small`/`medium` para qualidade) e clique em **Processar**. `cuda` exige bibliotecas CUDA 12 / cuDNN; use `cpu` se não souber.

## Saída
`output/<episódio>/` contém `corte_XX.mp4`, `corte_XX.srt`, `transcricao.json` e `relatorio_cortes.json` (timestamps + justificativa).

## Como os cortes são escolhidos
`clip_selector.py` avalia janelas de segmentos de fala (30–60 s, sempre começando/terminando em limites de fala, sem pausas longas) por vocabulário de suspense, conflito, reviravolta, humor e emoção, intensidade (!/?) e densidade de diálogo; escolhe os melhores sem sobreposição. É uma heurística local por palavras-chave, **não** uma análise semântica por LLM. Se houver menos de 5 trechos bons, a interface lista candidatos para seleção manual.

Análise por LLM exigiria API paga e envio da transcrição (texto, não o vídeo); não está habilitada e só deve ser adicionada com sua autorização.

## Enquadramento
Rostos são detectados (OpenCV Haar) em amostras do trecho. Se cabem em 9:16, o recorte é centrado neles; caso contrário (cena aberta ou sem rosto), o quadro inteiro é mantido sobre fundo desfocado, sem cortar elementos. A detecção é simples: rostos de perfil ou pequenos podem não ser detectados.

## Limitações
Um episódio por vez; transcrição em CPU é lenta (episódio de 45 min com `small` pode levar dezenas de minutos).

## Estilo Humor
Na interface, "Estilo: Humor" (padrao) prioriza piadas: vocabulario de reacao, troca rapida de falas, pausas com risada/claque (energia de audio entre falas) e cortes que terminam na punchline. Funciona melhor em series com claque ou reacoes sonoras; em desenhos sem claque (Simpsons/Family Guy) depende mais do ritmo e das palavras, entao revise os cortes.

## Layout (estilo Shorts de cortes)
Fontes 16:9: faixa de video central (sem cortar nada) sobre fundo desfocado, titulo amarelo acima (campo "Titulo" na interface), legenda branca em blocos curtos abaixo, marca dagua "CortaCena AI" no canto superior esquerdo (editar `watermark` em `video_editor.render_clip`). Fontes ja verticais ficam em quadro cheio.
