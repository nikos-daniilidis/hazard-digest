# Licences and notices for `data/assets/`

The files in this folder are **not** covered by the repository's MIT licence. Each has the licence below.

| File | Content | Licence |
|---|---|---|
| `ipcc_ar6_ts5_table.csv` | Transcription of IPCC AR6 WGI Table TS.5 | [CC BY-NC-ND 4.0](https://creativecommons.org/licenses/by-nc-nd/4.0/) (© IPCC) |
| `ar6_region_codes.csv` | Table region names matched to AR6 reference region acronyms (Hazard Digest) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| `cid_eu_taxonomy.csv` | Climatic impact-drivers matched to EU Taxonomy climate hazards (Hazard Digest) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |

To credit the two Hazard Digest files: "Hazard Digest, Nikos Daniilidis, CC BY 4.0".

## `ipcc_ar6_ts5_table.csv`

This is an unofficial transcription of Table TS.5 of the IPCC AR6 WGI Technical Summary. It is not endorsed by the IPCC. It is for **non-commercial use only**, and you may not share modified versions of it.

Source: the Cambridge University Press open access version of the report, table pages 122-128, https://doi.org/10.1017/9781009157896.002. All 1,602 category cells were checked by program against the colours in that PDF on 2026-12-16.

### What the categories mean

From the table caption:

> The colours represent their projected aggregate characteristic changes for the mid-21st century, considering scenarios RCP4.5, SSP2-4.5, SRES A1B, or above (RCP6.0, RCP8.5, SSP3-7.0, SSP5-8.5, SRES A2), which approximately encompasses global warming levels of 2.0°C to 2.4°C.

So a cell is one combined assessment, not a result for a single scenario, and it says nothing about lower-emissions scenarios such as SSP1-2.6.

The caption also says: "North Africa is not an AR6 WGI reference region, but assessment here is based upon the African portion of the Mediterranean reference region".

### What is left out

- Arrows (observed trends) and asterisks (attribution of observed changes).
- Footnote numbers for region-specific qualifiers and exceptions. The table says there are several (WGI Chapter 12, section 12.4).

Consult the original table before relying on any cell.

### Citation

Cite the Technical Summary as the source of the table:

> Arias, P.A., N. Bellouin, E. Coppola, R.G. Jones, G. Krinner, J. Marotzke, V. Naik, M.D. Palmer, G.-K. Plattner, J. Rogelj, M. Rojas, J. Sillmann, T. Storelvmo, P.W. Thorne, B. Trewin, K. Achuta Rao, B. Adhikary, R.P. Allan, K. Armour, G. Bala, R. Barimalala, S. Berger, J.G. Canadell, C. Cassou, A. Cherchi, W. Collins, W.D. Collins, S.L. Connors, S. Corti, F. Cruz, F.J. Dentener, C. Dereczynski, A. Di Luca, A. Diongue Niang, F.J. Doblas-Reyes, A. Dosio, H. Douville, F. Engelbrecht, V. Eyring, E. Fischer, P. Forster, B. Fox-Kemper, J.S. Fuglestvedt, J.C. Fyfe, N.P. Gillett, L. Goldfarb, I. Gorodetskaya, J.M. Gutierrez, R. Hamdi, E. Hawkins, H.T. Hewitt, P. Hope, A.S. Islam, C. Jones, D.S. Kaufman, R.E. Kopp, Y. Kosaka, J. Kossin, S. Krakovska, J.-Y. Lee, J. Li, T. Mauritsen, T.K. Maycock, M. Meinshausen, S.-K. Min, P.M.S. Monteiro, T. Ngo-Duc, F. Otto, I. Pinto, A. Pirani, K. Raghavan, R. Ranasinghe, A.C. Ruane, L. Ruiz, J.-B. Sallée, B.H. Samset, S. Sathyendranath, S.I. Seneviratne, A.A. Sörensson, S. Szopa, I. Takayabu, A.-M. Tréguier, B. van den Hurk, R. Vautard, K. von Schuckmann, S. Zaehle, X. Zhang, and K. Zickfeld, 2021: Technical Summary. In Climate Change 2021: The Physical Science Basis. Contribution of Working Group I to the Sixth Assessment Report of the Intergovernmental Panel on Climate Change [Masson-Delmotte, V., P. Zhai, A. Pirani, S.L. Connors, C. Péan, S. Berger, N. Caud, Y. Chen, L. Goldfarb, M.I. Gomis, M. Huang, K. Leitzell, E. Lonnoy, J.B.R. Matthews, T.K. Maycock, T. Waterfield, O. Yelekçi, R. Yu, and B. Zhou (eds.)]. Cambridge University Press, Cambridge, United Kingdom and New York, NY, USA, pp. 33−144. https://doi.org/10.1017/9781009157896.002. Table TS.5.

and Chapter 12 as the underlying assessment:

> Ranasinghe, R., A.C. Ruane, R. Vautard, et al., 2021: Climate Change Information for Regional Impact and for Risk Assessment. In Climate Change 2021: The Physical Science Basis [as above]. https://doi.org/10.1017/9781009157896.014

## `ar6_region_codes.csv`

The acronyms are those of the AR6 reference regions (Iturbide et al., CC BY 4.0; see `src/hazard_digest/reference/NOTICE.md`). The table itself gives names only. `ar6_code` is empty for North Africa, Pacific and the three "Arctic ..." regions, which have no outline among the reference regions this repository holds. Some table names differ from the ones in `ar6_regions.toml`, so join on the code.

## `cid_eu_taxonomy.csv`

This mapping is Hazard Digest's own interpretation, not part of the IPCC report or of the EU Taxonomy. It was drafted with an AI model and **has not been reviewed** against the EU Taxonomy text. An empty value means no hazard was matched.
