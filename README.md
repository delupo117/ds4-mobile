<p align="center">
  <img src="assets/banner.jpg" alt="DS4 Mobile" width="100%">
</p>

<h1 align="center">DS4 Mobile</h1>

<p align="center">
  Daemon em Python para controle DualShock 4 e DualSense no Android (Root + Termux) com clone único via <code>uinput</code>, macro YY sincronizado em pares e monitoramento de polling em tempo real.
</p>

## Recursos

- **Controle único (sem duplicar):** aplica `EVIOCGRAB` e oculta os nós físicos em `/dev/input/event*` enquanto o clone virtual assume o Slot 0, restaurando tudo automaticamente ao encerrar com `SIGTERM`.
- **Touchpad sem cursor na tela:** captura o touchpad separadamente (`TOUCHPAD_LEFT` remapeado para Share e `TOUCHPAD_RIGHT` como gatilho do macro).
- **Macro YY contínuo em pares:** usa `time.monotonic()` e fecha sempre em número par de toques para evitar trocas acidentais de arma (padrão `40/40/40 ms`).
- **Telemetria ao vivo:** grava `input_ms`, `last_ms`, `daemon_ms` e `hz` em `/data/local/tmp/ds4_mobile_stats.txt`.
- **USB e Bluetooth:** compatível com cabo OTG/USB-C (~4 ms / 250 Hz) e Bluetooth (UHID).

## Requisitos

- Android com **Root** (KernelSU, Magisk ou APatch)
- **Termux** com `python3` instalado
- Controle DualShock 4 ou DualSense (recomendado no cabo USB para menor latência)

## Como usar

Iniciar o daemon:

    bash scripts/start.sh

Monitorar latência (`ms`) e `Hz` em tempo real:

    bash scripts/monitor.sh

Encerrar restaurando o controle físico:

    bash scripts/stop.sh

## Configuração

O arquivo `/data/local/tmp/ds4_mobile_macro.conf` é recarregado automaticamente a cada `0.1s`, sem precisar reiniciar o daemon.
