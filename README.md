# 3D ASCII-Strand med Palmer — Mørk Modus (100% Svart-Hvitt, Null Blinking)

Et rent Python 3-prosjekt (kun standardbiblioteket + `tkinter`) som rendrer en **realistisk 3D-raytracet tropisk strand med 14 palmer, havbølger, Fresnel-speilbilder, trebrygge, strandhytte og spillbar figur** i ren 7-bits ASCII med mikroskopisk zoombar skrift (`2 px` – `16 px`).

* **Kun mørk modus (`#000000` bakgrunn, `#ffffff` ASCII-tegn):** Ingen RGB-farger brukes noe sted i programmet.
* **Helt uten blinking:** All flimring/tidsmodulering er fjernet. Bildet står helt rolig (kun radene rundt figuren oppdateres når du beveger deg), og fargetoner/materialpreg styres utelukkende statisk gjennom **avstand mellom tegn**, **radforskyvning/radtetthet**, **type ASCII-tegn** og **kontrastkurve**.

## Bilder

<img width="959" height="565" alt="image" src="https://github.com/user-attachments/assets/411afb2b-3610-433f-9476-da1915b741cf" />

<img width="958" height="545" alt="image" src="https://github.com/user-attachments/assets/3f7dbd05-373e-4978-8fbe-fed0f4e4dec9" />

## Statisk fargemanipulasjon i svart-hvitt

Hver piksel i 3D-stranden lagrer lysstyrke, 3D-dybde (Z-buffer) og **materialtype** (`Himmel`, `Hav`, `Sand`, `Palmeblader`, `Stammer/Tre`, `Figur`):

1. **Ønsket farge (`0`–`7`):** Velg blant 8 statiske målfarge-oppsett (`0`: Nøytral S/H, `1`: Rød, `2`: Oransje, `3`: Gul, `4`: Grønn, `5`: Cyan, `6`: Blå, `7`: Lilla) per materiale eller for hele scenen (`Tab`).
2. **Avstand mellom tegn (`Z`/`X` horisontalt `1..6`, `N`/`M` vertikal linjeavstand `0..4 px`, `,`/`.` kolonnefase, `K` radforskyvning, `L` radtetthet `1`/`2`):** Endrer gitteravstanden og romfrekvensen direkte uten blinking.
3. **Type tegn (`C`/`V`):** Bytt mellom 8 rene 7-bits ASCII tegnfamilier (`Full 70-tegn`, `Horisontal`, `Vertikal`, `Diagonal`, `Punkt/Sand`, `Bølge/Hav`, `Blokk/Tett`, `Gitter`).
4. **Oversiktsstripe (`T`):** Viser alle 7 målfarge-mønstrene side om side i ren statisk svart-hvitt ASCII.

## Kjøring

Pakk ut `ascii_beach_3d_dark.zip` og kjør fra mappen `ascii_beach_3d`:

```bash
python3 main.py
```

På Windows PowerShell:

```powershell
.\run.ps1
```

For ekstra mikroskopisk skrift og høyere oppløsning:

```bash
python3 main.py --font-size 2 --rows 160
```

## Kontroller

| Tast | Handling |
| :--- | :--- |
| `W` `A` `S` `D` / piltaster | Gå rundt på stranden, ut på trebryggen og mellom palmene |
| `Mellomrom` (`Space`) / `Shift` | Hopp / løp |
| `+` / `-` / `Ctrl + Musehjul` / `Home` | Zoom ASCII-skriften inn og ut (`2 px` – `16 px`) |
| `Q` / `E` | Bytt mellom 4 3D-kameraområder (bytter også automatisk ved kanten) |
| `Tab` | Velg materiale (`Himmel`, `Hav`, `Sand`, `Palmeblader`, `Stammer/Tre`, `Figur`, `ALLE`) |
| `0` – `7` | Sett ønsket statisk målfarge (`0`–`7`) |
| `Z` / `X` (eller `[` / `]`) | Endre **avstand mellom tegn** horisontalt (`1`–`6`) |
| `N` / `M` (eller `;` / `'`) | Endre vertikal linjeavstand (`0`–`4 px`) |
| `C` / `V` | Endre **type tegn** (8 ASCII-tegnfamilier) |
| `K` / `L` / `,` `.` | Radforskyvning / radtetthet (`1` eller `2`) / kolonnefase |
| `U` / `J` / `T` / `P` | Kontraststyrke / vis mønsteroversikt / tilbakestill standard |
| `R` / `Esc` | Tilbakestill figur / avslutt |
