# Enedis Excel Reference Population Schema

This schema was inspected from the local Enedis workbooks in `Documentation/`.
Each source workbook has one sheet named `Feuille 1`; headers are on row 1.

## Consumption by department

File: `consommation-electrique-par-secteur-dactivite-departement.xlsx`

Rows: 56,103 data rows. Columns: 40.

Columns:
`annee`, `code_departement`, `nom_departement`, `code_region`, `nom_region`,
`code_categorie_consommation`, `code_grand_secteur`, `code_secteur_naf2`,
`nb_sites`, `conso_totale_mwh`, `conso_moyenne_mwh`,
`nombre_de_mailles_secretisees`, `part_thermosensible`,
`conso_totale_usages_thermosensibles_mwh`,
`conso_totale_usages_non_thermosensibles_mwh`,
`thermosensibilite_totale_kwh_dju`,
`conso_totale_corrigee_de_l_alea_climatique_usages_thermosensibles_mwh`,
`conso_moyenne_usages_thermosensibles_mwh`,
`conso_moyenne_usages_non_thermosensibles_mwh`,
`thermosensibilite_moyenne_kwh_dju`,
`conso_moyenne_corrigee_de_l_alea_climatique_usages_thermosensibles_mwh`,
`dju_a_tr`, `dju_a_tn`, `nombre_d_habitants`,
`taux_de_logements_collectifs`, `taux_de_residences_principales`,
`superficie_des_logements_30_m2`, `superficie_des_logements_30_a_40_m2`,
`superficie_des_logements_40_a_60_m2`, `superficie_des_logements_60_a_80_m2`,
`superficie_des_logements_80_a_100_m2`, `superficie_des_logements_100_m2`,
`residences_principales_avant_1919`,
`residences_principales_de_1919_a_1945`,
`residences_principales_de_1946_a_1970`,
`residences_principales_de_1971_a_1990`,
`residences_principales_de_1991_a_2005`,
`residences_principales_de_2006_a_2015`,
`residences_principales_apres_2016`, `taux_de_chauffage_electrique`.

## Consumption by region

File: `consommation-electrique-par-secteur-dactivite-region.xlsx`

Rows: 8,095 data rows. Columns: 38.

Columns are the department consumption columns without
`code_departement` and `nom_departement`.

## Consumption by EPCI

File: `consommation-electrique-par-secteur-dactivite-epci.xlsx`

Rows: 450,923 data rows. Columns: 43.

Columns are the department consumption columns plus `code_epci`, `nom_epci`,
and `type_epci`.

## Electrical balance

File: `bilan-electrique.xlsx`

Rows: 40 data rows. Columns: 14.

Columns:
`date`, `injection_rte`, `injection_eld`,
`production_telerelevee_a_courbe_de_charge`,
`production_profilee_a_index`, `refoulement`, `soutirage_eld`,
`pertes_bouclantes_normalisees`, `date_photo_des_donnees`,
`consommation_hta_segments_c1_c2_c3`, `consommation_bt_36_segment_c4`,
`consommation_bt_36_segment_c5`,
`consommation_bt_36_segment_c5_profil_professionnel`,
`consommation_bt_36_segment_c5_profil_residentiel`.

## Production by IRIS

File: `production-electrique-par-filiere-a-la-maille-iris.xlsx`

Rows: 283,857 data rows. Columns: 26.

Columns:
`annee`, `nom_iris`, `code_iris`, `type_iris`, `nom_commune`,
`code_commune`, `nom_epci`, `code_epci`, `type_epci`, `nom_departement`,
`code_departement`, `nom_region`, `code_region`, `domaine_de_tension`,
`nb_sites_photovoltaique_enedis`,
`energie_produite_annuelle_photovoltaique_enedis_mwh`,
`nb_sites_eolien_enedis`, `energie_produite_annuelle_eolien_enedis_mwh`,
`nb_sites_hydraulique_enedis`,
`energie_produite_annuelle_hydraulique_enedis_mwh`,
`nb_sites_bio_energie_enedis`,
`energie_produite_annuelle_bio_energie_enedis_mwh`,
`nb_sites_cogeneration_enedis`,
`energie_produite_annuelle_cogeneration_enedis_mwh`,
`nb_sites_autres_filieres_enedis`,
`energie_produite_annuelle_autres_filieres_enedis_mwh`.

## Production by commune

File: `production-electrique-par-filiere-a-la-maille-commune.xlsx`

Rows: 222,192 data rows. Columns: 23.

Columns are the IRIS production columns without `nom_iris`, `code_iris`,
and `type_iris`.

## Production by EPCI

File: `production-electrique-par-filiere-a-la-maille-epci.xlsx`

Rows: 31,725 data rows. Columns: 21.

Columns are the commune production columns without `nom_commune` and
`code_commune`.

## Combination model

The mock builds an in-memory population from all seven workbooks. Production
IRIS rows are preferred as geography anchors, then commune, then EPCI. A
matching consumption row is sampled on the same EPCI and year, with fallbacks
to department and region. Numeric generated values use bounded Gaussian noise.
Generated profiles carry a fingerprint and generation token so two users do
not receive identical values.
