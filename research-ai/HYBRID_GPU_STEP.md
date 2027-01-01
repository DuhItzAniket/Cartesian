# The network's part of the hybrid method, on a laptop with a graphics card

The hybrid method ranks laws from trained lists and accepts proposals of the network ([METHODS.md, section 14.9](../docs/METHODS.md#149-hybrid-method)). The weights of the network are on Google Drive and not on the machine where the lists were trained. This step lets the network answer the validation inputs once. Its output, a text file of a few megabytes, goes back; the weights stay where they are.

What the step needs: the laptop (Windows 11, NVIDIA RTX 4050 with 6 GB), about 8 GB of free disk space, an internet connection for the installation. Nothing is trained. The input file holds no answers, and the program refuses a file that does.

## 1. Files

| File | From | Check |
|---|---|---|
| the repository, branch `hybrid-method` (later `main`) | GitHub | `git log -1` |
| `best.pt`, 559.2 MB, the weights of the registered run | Google Drive, `Cartesian/runs/implicate_v3_main/checkpoints/best.pt` | SHA-256 `c90a99b0f40aeb7b5f53df30af0286fa2729a5cd8555b8e3cc5e32e299cd012d`; the program checks it |
| `validation_inputs.jsonl`, 7.2 MB, 1,020 inputs | sent with this guide as `validation_inputs.zip` | SHA-256 `e331f198181120fe49a70796f2c063c5a66914cdb1e44bd3fbcf19abb2261f86` |

Put the last two into a folder outside the repository, for example `C:\cartesian-data`. Weights and data are never committed.

## 2. Python and PyTorch

In PowerShell, in the folder of the repository. Python 3.10 or later is needed (`py --version`).

```powershell
py -m venv C:\cartesian-data\venv
C:\cartesian-data\venv\Scripts\python.exe -m pip install --upgrade pip
C:\cartesian-data\venv\Scripts\python.exe -m pip install numpy
C:\cartesian-data\venv\Scripts\python.exe -m pip install torch --index-url https://download.pytorch.org/whl/cu126
C:\cartesian-data\venv\Scripts\python.exe -c "import torch; print(torch.__version__, torch.cuda.is_available(), torch.cuda.get_device_name(0))"
```

The last line has to print a version of 2.6 or later, `True` and the name of the card. If it prints `False`, or if pip finds no package at this address, take the command for *Windows, Pip, CUDA* from <https://pytorch.org/get-started/locally/>. PyTorch brings its own CUDA libraries; only the ordinary NVIDIA driver has to be installed.

Under Linux the commands are the same with `python3`, `~/cartesian-data/venv/bin/python` and `/` in the paths.

## 3. A trial with 5 inputs

```powershell
C:\cartesian-data\venv\Scripts\python.exe research-ai\cartesian_ai\decode_hypotheses.py decode `
  --inputs C:\cartesian-data\validation_inputs.jsonl --checkpoint C:\cartesian-data\best.pt `
  --out C:\cartesian-data\validation_hypotheses.jsonl --limit 5
```

It computes the checksum of the weights, names the card, and shows the time per input. From this the time of the whole run follows; it was not measured before.

## 4. The run

The same command without `--limit 5`. It continues after the 5 inputs of the trial.

- Progress appears every ten seconds with the time that is left.
- `Ctrl+C`, a restart or an empty battery do no harm: the same command continues. Finished inputs are not decoded again, and an unfinished last line is removed.
- Connect the charger and switch off sleep for this time (*Settings, System, Power*).
- The settings are those of the registered run: beam 5, 32-bit floats, one input at a time. Do not change them. If weights, inputs or settings differ from those of the first line of the output, the program stops and leaves the file alone.
- Without a card, `--device cpu` works and is slower. If the card reports too little memory, close other programs that use it and start again.

The last line names the output and its SHA-256.

## 5. Back

Send `validation_hypotheses.jsonl` and the last line of the output. Do not commit the file.

On the machine with the records two commands follow. Both refuse hypotheses of other weights or settings. The first chooses the weight of the proposals by the rule that was written before ([selection_rule.json](../benchmarks/hybrid/selection_rule.json)); 0, the method without the network, is among the choices. The second scores the validation records with it.

```bash
python3 research-ai/cartesian_ai/hybrid_eval.py weigh --table table.pkl --rules benchmarks/hybrid/tuning.json \
    --records validation.jsonl --hypotheses validation_hypotheses.jsonl --out weight.json
python3 research-ai/cartesian_ai/hybrid_eval.py score --table table.pkl --rules benchmarks/hybrid/tuning.json \
    --records validation.jsonl --hypotheses validation_hypotheses.jsonl --weight W --rows-out rows.jsonl --out report.json
```

The result is reported beside the same method without the network, whatever it is.

## 6. Not in this step

The inputs of the new test records are decoded later, after the protocol has been registered ([protocol_draft.json](../benchmarks/hybrid/protocol_draft.json) is a draft). Do not decode them now, and do not run the program with other settings to compare.

## Text for the session on the laptop

> Work in the repository Cartesian: `git fetch`, then branch `hybrid-method`. Read `research-ai/HYBRID_GPU_STEP.md` and carry out sections 1 to 4 on this laptop (Windows 11, RTX 4050 with 6 GB).
>
> - I put `best.pt` and `validation_inputs.zip` into `C:\cartesian-data`. Unpack the second one there; it holds `validation_inputs.jsonl`. Do not copy them into the repository, do not commit or upload them, and do not print their content.
> - Check both checksums of section 1 first. Stop and tell me if one differs.
> - Create the Python environment in `C:\cartesian-data\venv`. Do not change the system's Python or the graphics driver. If CUDA is not found, tell me what `nvidia-smi` and PyTorch say before you try something else.
> - Run the trial with 5 inputs and tell me the time per input and the expected time of the whole run. Then run the whole file. If it is interrupted, start the same command again.
> - Use the settings of the guide. Do not train anything, do not change the program, do not look for the answers of these inputs, and do not judge the hypotheses.
> - At the end give me: the path and SHA-256 of `validation_hypotheses.jsonl`, its number of lines (1,021 with the first line), its first line, the total time, and everything that did not go as described.
