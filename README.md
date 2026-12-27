# 3D ASCII-Strand med Palmer — Mørk Modus (100% Svart-Hvitt, Null Blinking)

Et rent Python 3-prosjekt (kun standardbiblioteket + `tkinter`) som rendrer en **realistisk 3D-raytracet tropisk strand med 14 palmer, havbølger, Fresnel-speilbilder, trebrygge, strandhytte og spillbar figur** i ren 7-bits ASCII med mikroskopisk zoombar skrift (`2 px` – `16 px`).

* **Kun mørk modus (`#000000` bakgrunn, `#ffffff` ASCII-tegn):** Ingen RGB-farger brukes noe sted i programmet.
* **Helt uten blinking:** All flimring/tidsmodulering er fjernet. Bildet står helt rolig (kun radene rundt figuren oppdateres når du beveger deg), og fargetoner/materialpreg styres utelukkende statisk gjennom **avstand mellom tegn**, **radforskyvning/radtetthet**, **type ASCII-tegn** og **kontrastkurve**.

## Bilder (med GDI kalibrering, hvor alle asci mønstre er svart/hvit)

<img width="896" height="550" alt="image" src="https://github.com/user-attachments/assets/6b517ea2-152b-4738-864c-8b0109606e75" />
<img width="915" height="548" alt="image" src="https://github.com/user-attachments/assets/6fe24cd1-68a9-4b8a-9e93-a1fdd9a41574" />


## Bilder (uten GDI kalibrering, opp mot svart/hvit ascii mønstre)

<img width="959" height="565" alt="image" src="https://github.com/user-attachments/assets/411afb2b-3610-433f-9476-da1915b741cf" />

<img width="958" height="545" alt="image" src="https://github.com/user-attachments/assets/3f7dbd05-373e-4978-8fbe-fed0f4e4dec9" />


## Statisk fargemanipulasjon i svart-hvitt

Hver piksel i 3D-stranden lagrer lysstyrke, 3D-dybde (Z-buffer) og **materialtype** (`Himmel`, `Hav`, `Sand`, `Palmeblader`, `Stammer/Tre`, `Figur`):

1. **Mikro-Farge 2px modus (`F` / `--micro`):** Egen modus som zoomer ASCII-skriften ut til `2 px`, men automatisk skalerer opp ASCII-rutenettet (f.eks. `897×168` i stedet for `449×126`) slik at **hele skjermen beholder eksakt samme fulle størrelse og utsnitt** uten å krympe. Modusen kalibrerer den valgte monospace-fontens faktiske ClearType/subpiksel-respons i svart-hvitt (via Windows GDI, med forhåndskalibrert Consolas-2px-fallback på andre systemer) og velger optimale 4-tegns, 2-tegns eller 1-tegns ASCII-sekvenser i et 2×2 sjakkbrettmønster. Dermed vises himmel, hav, sand, palmeblader, stammer og figur (eller hele skjermen via `Tab` -> `ALLE`) med jevne, presise opplevde farger — 100 % i ren `#000000` / `#ffffff` 7-bits ASCII uten blinking.
2. **Ønsket farge (`0`–`7`):** Velg blant 8 statiske målfarge-oppsett (`0`: Nøytral S/H, `1`: Rød, `2`: Oransje, `3`: Gul, `4`: Grønn, `5`: Cyan, `6`: Blå, `7`: Lilla) per materiale eller for hele scenen (`Tab`).
3. **Avstand mellom tegn (`Z`/`X` horisontalt `1..6`, `N`/`M` vertikal linjeavstand `0..4 px`, `,`/`.` kolonnefase, `K` radforskyvning, `L` radtetthet `1`/`2`):** Endrer gitteravstanden og romfrekvensen direkte uten blinking.
4. **Type tegn / sekvensstrategi (`C`/`V`):** I normal modus byttes mellom 8 rene 7-bits ASCII tegnfamilier (`Full 70-tegn`, `Horisontal`, `Vertikal`, `Diagonal`, `Punkt/Sand`, `Bølge/Hav`, `Blokk/Tett`, `Gitter`). I Mikro-Farge 2px modus byttes mellom 5 sekvensstrategier (`Balansert 4-sjakk`, `Maks Farge 4-sjakk`, `Dyp Kontrast`, `2-tegn Par`, `Enkelttegn 1-glyf`).
5. **Oversiktsstripe (`T`):** Viser alle målfarge-mønstrene side om side i ren statisk svart-hvitt ASCII (og ekte kalibrerte 2 px fargeprøver i Mikro-Farge modus).

## Kjøring

Kjør fra mappen `ascii_beach_3d`:

```bash
python3 main.py
```

Start direkte i **Mikro-Farge 2px modus** (full skjermstørrelse med kalibrerte 2 px S/H ASCII-sekvenser):

```bash
python3 main.py --micro
```

På Windows PowerShell:

```powershell
.\run.ps1
.\run.ps1 --micro
```

For ekstra mikroskopisk skrift og høyere oppløsning i normal modus:

```bash
python3 main.py --font-size 2 --rows 160
```

## Kontroller

| Tast | Handling |
| :--- | :--- |
| `F` | Slå av/på **Mikro-Farge 2px modus** (utzoomet 2 px skrift, full skjermstørrelse + kalibrerte S/H ASCII-sekvenser) |
| `W` `A` `S` `D` / piltaster | Gå rundt på stranden, ut på trebryggen og mellom palmene |
| `Mellomrom` (`Space`) / `Shift` | Hopp / løp |
| `+` / `-` / `Ctrl + Musehjul` / `Home` | Zoom ASCII-skriften inn og ut (`2 px` – `16 px` i normal modus) |
| `Q` / `E` | Bytt mellom 4 3D-kameraområder (bytter også automatisk ved kanten) |
| `Tab` | Velg materiale (`Himmel`, `Hav`, `Sand`, `Palmeblader`, `Stammer/Tre`, `Figur`, `ALLE`) |
| `0` – `7` | Sett ønsket statisk målfarge (`0`–`7`) |
| `Z` / `X` (eller `[` / `]`) | Endre **avstand mellom tegn** horisontalt (`1`–`6`) |
| `N` / `M` (eller `;` / `'`) | Endre vertikal linjeavstand (`0`–`4 px`) |
| `C` / `V` | Endre **type tegn** (normal) eller **sekvensstrategi** (Mikro-Farge 2px) |
| `K` / `L` / `,` `.` | Radforskyvning / radtetthet (`1` eller `2`) / kolonnefase |
| `U` / `J` / `T` / `P` | Kontrast-/fargestyrke / vis mønster- eller fargeoversikt / tilbakestill standard |
| `R` / `Esc` | Tilbakestill figur / avslutt |
