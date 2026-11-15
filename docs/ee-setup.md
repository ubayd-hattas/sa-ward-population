# Earth Engine setup for uploads and exports

`wardpop ee upload-wards` and `wardpop ee extract` write assets into the Cloud project set in
`EE_PROJECT` (see `.env.example`). Reading public datasets (`wardpop ee check`) works without
this; writing assets does not.

## Blocker found on 15 November 2026 (T1.2)

The project is registered for noncommercial use (`getProjectConfig` reports
`REGISTERED_NOT_COMMERCIALLY`), but its asset root `projects/<project>/assets` does not exist
for the signed-in account. Earth Engine answered "does not exist or doesn't allow this
operation" to `createFolder`, `listAssets` and `getAsset` on it. Nothing can be uploaded until
this is fixed. I do not know which of the causes below applies.

What the Earth Engine documentation says (read 15 November 2026):

- [Access control](https://developers.google.com/earth-engine/guides/access_control): creating
  assets needs the Earth Engine Resource Writer role (`roles/earthengine.writer`) or Earth
  Engine Admin (`roles/earthengine.admin`). Using the API needs `serviceusage.services.use` on
  the project, and the Earth Engine API must be enabled on the project. The page does not say
  whether a project Owner gets asset rights automatically.
- [Managing assets](https://developers.google.com/earth-engine/guides/manage_assets): "Assets
  are owned by a Cloud project. The project name defines the root of the asset directory." It
  does not say how the root is first created.

## What Ubayd needs to do (browser, not scriptable from here)

1. Open the [Code Editor](https://code.earthengine.google.com/) with the same Google account
   used for `uv run earthengine authenticate`. In the Assets tab, find the project and try
   NEW, then Folder, named `wardpop`.
2. If that fails, open the project in the Google Cloud console. Check that the Earth Engine
   API is enabled, and that your account has Earth Engine Resource Writer or Earth Engine
   Admin under IAM. Add the role if it is missing. None of this needs a billing account.
3. Run `uv run wardpop ee upload-wards --province WC`. It creates `wardpop/` itself if step 1
   did not.

## Facts measured while building T1.2

- Earth Engine refuses a request larger than 10,485,760 bytes. 4.9 MB of ward GeoJSON went
  through, 9 MB did not, so uploads go in chunks of at most 3 MB (`EE_UPLOAD_CHUNK_BYTES`).
  Western Cape is 11.3 MB as GeoJSON; Eastern Cape and KwaZulu-Natal are about four times that.
- A finished task's status carries `batch_eecu_usage_seconds`. That is what the EECU log
  (`data/interim/ee/eecu-log.csv`) records.
- On the Cape Town test box, thresholding presence at the native 0.5 m and averaging to 4 m
  with `reduceResolution` agreed with a pure 0.5 m reduction to within 0.2% for count, built
  area and volume. Reducing at 4 m without `reduceResolution` lost 1.4% of built area and
  2.7% of volume (up to 7% at 10 m).
- Three live wards (two in Cape Town, one west of 18 degrees east) gave the same results in
  UTM 34S and 33S to within 0.01%, and valid-pixel area equal to ward area (coverage 1.0000).
- Earth Engine's area for those wards was 3e-4 to 5e-4 above the stored `area_km2`. Upload
  verification allows 0.2%.

Asset paths in logs, reports and the metadata JSON are relative to the asset root, so the
project ID does not appear in them.
