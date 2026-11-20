# Runtime Python oficial

- **Escopo:** qual interpretador executa o LENS NEXT, como ele é verificado e quais pontos de entrada o usam.
- **Atualizado em:** 2026-11-04
- **Status:** regra obrigatória (definida pelo responsável do projeto em 2026-11-04)
- **Relacionados:** [instalação](setup.md) · [testes](testing.md) · ADR-0002 (dados fora do OneDrive)

## 1. Regra

O **Python 3.12.10 do ambiente virtual oficial** é o único runtime de execução do LENS NEXT. Nenhuma operação da
aplicação pode usar outro interpretador, nem em silêncio: nem o Python global (3.14.x ou 3.12 base), nem venvs
temporários, nem o `.venv` da raiz do projeto, nem venvs de outros projetos.

| Item | Valor |
|---|---|
| Venv oficial | `%USERPROFILE%\.tatuai\lens-next\venv` (fora do OneDrive, ADR-0002) |
| Interpretador | `%USERPROFILE%\.tatuai\lens-next\venv\Scripts\python.exe` (`pythonw.exe` só para o servidor sem console) |
| Versão exigida | exatamente **3.12.10** (`pyproject.toml`: `>=3.12,<3.13`, sem alteração) |
| Base do venv | `%LOCALAPPDATA%\Python\pythoncore-3.12-64` (`include-system-site-packages = false`) |
| `site-packages` | `%USERPROFILE%\.tatuai\lens-next\venv\Lib\site-packages` |

O local do venv é **fixo** e não acompanha `LENS_NEXT_HOME`. `LENS_NEXT_HOME` muda só a pasta de dados (útil para
testes com histórico temporário), nunca o interpretador.

O `.venv` na raiz do projeto existe, é 3.12.10, mas está vazio (sem dependências). Ele **não** é o runtime oficial e
foi preservado sem alteração; o VS Code está configurado para não usá-lo.

## 2. Forma obrigatória de execução

```powershell
$py = "$env:USERPROFILE\.tatuai\lens-next\venv\Scripts\python.exe"
& $py -m lens_next check
& $py -m pip install -r requirements.lock.txt
```

Ou, com verificação automática antes de executar (recomendado para testes, scripts e manutenção):

```powershell
.\tools\lens-python.ps1 -m pytest -q -p no:cacheprovider
.\tools\lens-python.ps1 -m lens_next models verify
.\tools\lens-python.ps1 -m pip list
```

Nunca use `python`, `python3`, `py` ou `pip` soltos: neste computador `python`/`pip` apontam para o Python 3.14 global
(`%LOCALAPPDATA%\Python\bin`). Ativar o venv não basta; o caminho efetivo é que é verificado.

## 3. Verificações

Antes de qualquer operação, são conferidos: `sys.executable`, `sys.version` (exatamente 3.12.10), `sys.prefix`
(deve ser o venv oficial), `sys.base_prefix` (deve ser diferente de `sys.prefix`, ou seja, dentro de um venv) e o
local efetivo dos pacotes. Qualquer falha interrompe a operação.

| Onde | O que verifica | Falha |
|---|---|---|
| `src/lens_next/system/interpreter.py` | versão, venv, venv oficial; origem de cada módulo essencial | fonte única da regra em Python |
| `python -m lens_next serve` | `interpreter_problems()` | recusa iniciar (código 2), nada é registrado em `run\server.json` |
| `python -m lens_next check` | idem + cada dependência essencial precisa vir do `site-packages` do venv | `ok: false` com os problemas |
| `launcher/Start-LensNext.ps1` | versão, prefix, base_prefix e `purelib` antes do `check` | caixa de mensagem "Runtime Python incorreto" + log |
| `tools/lens-python.ps1` | idem ao launcher, depois repassa os argumentos | código 3, nada é executado |

O launcher, `tools/lens-python.ps1` e as configurações do VS Code definem `PYTHONNOUSERSITE=1`, para que o
`site-packages` do usuário (`AppData\Roaming\Python`) nunca se misture ao venv.

## 4. Pontos de entrada

| Ponto de entrada | Runtime |
|---|---|
| Atalho `LENS_NEXT` → `launcher\lens-next.vbs` → `Start-LensNext.ps1` | venv oficial (`python.exe` para `check`/`models`, `pythonw.exe` para `serve`), validado antes |
| `launcher\Stop-LensNext.ps1` | não executa Python; só encerra o processo registrado se o executável conferir |
| VS Code (`.vscode/settings.json`, `launch.json`, `tasks.json`) | `${env:USERPROFILE}\.tatuai\lens-next\venv\Scripts\python.exe` |
| Testes (`tests/`) | `tools\lens-python.ps1 -m pytest` ou o `python.exe` do venv explicitamente |
| Testes com dados temporários (e2e, checagem visual) | venv oficial + `LENS_NEXT_HOME` temporário; nunca um venv temporário |
| Subprocessos da aplicação | a aplicação não inicia subprocessos Python (só `nvidia-smi`, em `system/hardware.py`) |
| Provisionamento de pesos | `-m lens_next models install` pelo launcher, no venv oficial |

## 5. Dependências

- Instale e atualize só no venv oficial: `& $py -m pip install -r requirements.lock.txt`.
- Toda mudança de dependência é registrada em `pyproject.toml` e `requirements.lock.txt`.
- Não instale pacotes no Python global, não use venvs de outros projetos e não crie outro venv para contornar
  incompatibilidades sem autorização.

## 6. Proibições

Não migrar para Python 3.14; não trocar o runtime por conveniência; não instalar dependências globalmente; não usar o
interpretador de outro projeto; não presumir que ativar o venv é suficiente; não modificar nem recriar o venv
oficial sem necessidade comprovada.

## 7. Pendências conhecidas (não resolvidas — decisão de 2026-11-04: só documentar por enquanto)

1. **Pacotes da aplicação no Python global.** Inventário de 2026-11-04:
   - Python 3.14 global (`pythoncore-3.14-64`): fastapi 0.141.1, uvicorn 0.52.4, onnxruntime 1.31.1, rapidocr 3.10.0,
     numpy 2.3.5, pillow 12.3.0, opencv-python/-headless 5.0.0.93, opencv-contrib-python 4.10.0.84, pypdfium2 5.13.0,
     python-docx 1.2.0, psutil 7.2.2, pyclipper 1.4.0, PyYAML 6.0.2, python-multipart 0.0.32, paddleocr 3.7.0,
     paddlex 3.7.2, pytest 8.3.5, pytest-cov 7.1.0.
   - Python 3.12 base (`pythoncore-3.12-64`): numpy 2.5.4, onnxruntime 1.31.1, opencv-python/-headless 5.0.0.93,
     pillow 13.0.0, pyclipper 1.4.0, PyYAML 6.0.3, rapidocr 3.10.0.
   Não foram desinstalados (podem servir a outros projetos). Com as verificações acima, a aplicação não os usa.
2. **LAB** (`lab/`): roda com `%USERPROFILE%\LENS_ZERO_runtime\venv-paddle312` (venv de outro projeto) e com o Python
   global, por causa do PaddleOCR. Está fora desta regra até nova decisão.
3. **Pastas temporárias de pip na raiz** (`pip-build-tracker-*`, `pip-ephem-wheel-cache-*`, `pip-install-*`): sobras
   de uma instalação; não foram apagadas.
