# Public outdoor camera data and GPU access

Checked on 23 December 2026. The team is looking for outdoor streets and waste collection points. The existing model ranks ten ordinary actions. Waste dumping needs a separate label, examples of lawful disposal and an independent evaluation of event timing. The tests used no private footage or paid resources.

## GPU options

**Verified on 23 December 2026.** Google Colab allocated a free NVIDIA Tesla T4 with 14.6 GiB of memory. PyTorch ran a CUDA matrix multiplication and a backward pass. All 16,384 entries matched the CPU reference and the gradients matched the expected values. The CLI released the runtime and Colab reported zero active assignments. Future allocations depend on availability.

| Provider | How to start | Access status |
|---|---|---|
| [Google Colab](https://colab.research.google.com/) | Sign in, upload [MEVA_GPU.ipynb](MEVA_GPU.ipynb), select **Runtime → Change runtime type → GPU**, and run all cells. | [Free resources and limits vary](https://research.google.com/colaboratory/faq.html). Check the first cell for a successful CUDA operation. |
| [Kaggle Notebooks](https://www.kaggle.com/code) | Import the same notebook and enable a GPU and internet access in session settings. Keep outputs private. | [Kaggle supports GPU accelerators](https://github.com/Kaggle/kaggle-cli/blob/main/docs/kernels.md). Check availability in the signed-in account. |
| [Runpod](https://www.runpod.io/pricing) | A paid alternative if free GPUs are unavailable. Check the console price, storage and runtime charges first. | No instance provisioned or billed. |

### Check GPU access from the project root

The local Intel HD Graphics 620 passed a Vulkan matrix multiplication check against all 16,384 CPU reference values. The installed PyTorch build is CPU-only and the VideoMAE notebook requires CUDA. To repeat the Intel test, run `uv run --isolated --with wgpu==0.33.0 training/check_gpu.py --vulkan`.

The [Google Colab CLI](https://github.com/googlecolab/google-colab-cli) is installed on this computer. Run `colab usage` in a private terminal to sign in and check the account balance. Review Google's permissions before granting access and enter any authorization code only in that terminal. A Drive connection alone does not allocate a runtime.

For a free test, first check that the account has no paid compute units or billing enabled. If eligible, run the command below. It sends only [check_gpu.py](check_gpu.py), which uses synthetic matrices, checks CUDA results and gradients, and prints the GPU name and memory. The CLI requests a fresh T4 and releases it when the script finishes. Check `colab sessions` after an interruption. The test does not start model training.

```bash
colab run --gpu T4 --timeout 180 training/check_gpu.py
```

The notebook bundles public indexes and loader code. It does not require the repository, API keys, a Drive mount or local video files. Its default run checks CUDA, FFmpeg, internet connectivity, the dataset split and one verified public clip. The optional [VideoMAE checkpoint](https://huggingface.co/MCG-NJU/videomae-base-finetuned-kinetics) carries [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/). For eligible noncommercial research set `RUN_NONCOMMERCIAL_RESEARCH = True` and run all cells. The notebook fine-tunes the last two blocks, normalization and head, retaining the best validation epoch. For other uses, resolve model rights first. The checkpoint terms are distinct from the video licenses.

The comparison stays off by default. Run only the last cell after enabling `EVALUATE_FROZEN_MODEL` to score a frozen candidate. Save the `meva_videomae` output folder before disconnecting. A separate [Video Swin experiment](README.md#video-swin-gpu-experiment) used the T4 for public video feature extraction and a local CPU for classifier training. VideoMAE training has yet to run on a hosted accelerator. Local checks covered the notebook format, a real public clip and a small randomly initialized model on synthetic input.

## Public data for streets and collection points

| Dataset | Scope and access | Project decision |
|---|---|---|
| [MERL Street Scene](https://zenodo.org/records/10870472) | Fixed outdoor camera, 46 training sequences and 35 test sequences. [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) requires credit, change notices and ShareAlike where applicable to shared adaptations. | Three indexed public training excerpts, 90 frames each. Use for background and false-alarm checks after review. No dumping labels inferred. |
| [MEVA](https://mevadata.org/) | Kitware and IARPA activity footage, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Includes staged scenarios. | The notebook uses the existing 214 training, 20 validation and 69 comparison windows. Retain attribution, license and modification notes. |
| [Out the Window](https://github.com/stresearch/otw) | Castanon, Shnidman, Anderson and Byrne, 2019. [Publisher terms and counts](https://raw.githubusercontent.com/stresearch/otw/master/README.md) list CC BY 4.0. Staged high-angle scenes include 333 texting and 173 phone-call activities across Homes and Lots. | Verified the archive header by range request. No full 48 GB download. Check label mappings and group by source video before training. |
| [Dhaka Street Cleanliness](https://data.mendeley.com/datasets/23j6fftdyz/1) | Rahman et al., 2026. More than 1,800 real street images with three cleanliness grades, CC BY 4.0. | Candidate for a scene-level baseline. Images alone cannot determine the actor or the onset of dumping. |
| [StreetView-Waste](https://streetview-waste.di.ubi.pt/) | Collection-truck imagery of waste containers and overflow. The [publisher specifies an academic data agreement](https://github.com/DiogoJPaulo/StreetView-Waste#dataset-overview). | Excluded pending applicable terms. Container tracking and overflow are different from detecting a person leaving waste. |
| [MIVIA-IWDD-500](https://github.com/MiviaLab/IllegalWasteDumping) | 400 development and 100 public comparison videos. Includes real collection points and roadside events. [Contest instructions](https://mivia.unisa.it/iwddcontest2027/) describe the access route. | Best match for dumping. No project-specific approval covering training, evaluation and cloud processing was found. Do not assume a public folder link grants those permissions. No video was retrieved. |
| [VIRAT](https://viratdata.org/) | Stationary surveillance video. The [usage agreement](https://viratdata.org/resources/VIRAT-Video-Data-Set-Protection-Agreement-1-4-11.pdf) requires signatures from people with access and safeguards for personal information. | Excluded from the public-only pilot. |

## Verify the public street excerpts

Run from the project root using the existing environment.

```bash
.venv/bin/python training/street_scene_public.py
```

[street_scene_public.json](street_scene_public.json) pins three archive ranges from the training partition and their SHA-256 digests. The reader transfers about 60 MB in total. It verifies the ranges, JPEG checksums, ordering and resolution and decodes all 270 frames in memory. It writes no frames and never opens MERL's test sequences. The three views come from one camera, so they cannot establish performance at other sites.

Source credit goes to Mitsubishi Electric Research Laboratories, Street Scene release 2023, [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). Cite Ramachandra and Jones, *Street Scene*, WACV 2020. The project selected the first six seconds of Train001, Train015 and Train040, preserving 15 fps and the original 1280 × 720 size.
