# Contador de FluxoV2

Sistema local de contagem de entrada de pessoas via RTSP, YOLO e rastreamento persistente.

## Requisitos

- Windows
- Python 3.10+
- Câmera IP acessível via RTSP

## Instalação

```powershell
cd C:\ARQUIVOS\PythonProjetos\ContadorFluxov2
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
```

## Execução

```powershell
python main.py
```

O arquivo `fluxo_entradas.csv` será criado automaticamente na primeira entrada confirmada.

## Calibração Visual

```powershell
python calibrador.py
```

Controles:

- Arraste os pontos laranja para ajustar a ROI.
- Arraste as pontas da linha azul ou verde para inclinar/ajustar as zonas.
- Arraste os cantos roxos para ajustar manualmente a area de inferencia do YOLO.
- Pressione `[` e `]` para ajustar a margem roxa quando o modo automatico estiver em uso.
- Pressione `s` para salvar no `config.json`.
- Pressione `r` para restaurar o estado inicial da sessão.
- Pressione `q` para sair.

## Ajuste de ROI

Edite `config.json` para ajustar:

- `roi_polygon`: polígono do vão da porta.
- `entry_line_y`: linha virtual de disparo.
- `top_zone_y`: limite superior usado para validar que a pessoa veio da rua/calçada.

Pressione `q` na janela do OpenCV para encerrar.

## Build Windows

```powershell
powershell -ExecutionPolicy Bypass -File .\build_exe.ps1
```

Arquivos gerados em `dist\ContadorFluxoV2`:

- `ContadorFluxoV2.exe --no-preview`: contador em segundo plano sem janela.
- `ContadorFluxoV2.exe`: contador com preview.
- `CalibradorFluxoV2.exe`: ajuste visual.
- `ContadorFluxoV2Tray.exe`: app na bandeja perto do relogio.

No modo instalado, os `.exe` ficam em `C:\Program Files (x86)\ContadorFluxoV2`, mas os arquivos editaveis e gerados ficam em `C:\ProgramData\ContadorFluxoV2`:

- `config.json`: configuracoes da loja/camera/preview/calibracao.
- `fluxo_entradas.csv`: entradas registradas.
- `logs`: logs do tray e do contador.
- `capturas_entradas`: imagens salvas das entradas.

Configuração do modo de execução:

```json
"app": {
  "show_preview": false,
  "auto_start_counter": true,
  "start_minimized_to_tray": true
}
```

- `show_preview: false`: contador roda sem janela.
- `auto_start_counter: true`: o app de bandeja inicia o contador automaticamente.
- `start_minimized_to_tray: true`: usado pelo instalador/atalho para abrir o app de bandeja ao iniciar o Windows.
