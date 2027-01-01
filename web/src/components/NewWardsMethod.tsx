import Link from 'next/link'

// Shown on the method page only in a build with NEW_WARDS=1. Numbers: docs/data-card.md section 10
// and docs/model-card.md section 13.
export function NewWardsMethod() {
  return (
    <>
      <h2 id="new-wards">Figures for the 2026 wards</h2>
      <p>
        The <Link href="/new-wards/" className="link">2026 wards</Link> page shows two separate
        figures for each of the 4,485 wards of 2026. Both are 2022 people on 2026 boundaries. The
        rest of this page is about the 2020 wards.
      </p>
      <ul>
        <li>
          <strong>The carried figure</strong> is Stats SA&rsquo;s 2022 ward figure, split between
          the new wards by where the buildings were in 2022. 1,047 wards did not change and show
          Stats SA&rsquo;s own figure. Where a 2020 figure looks too low or too high for the area,
          the carried figure will too.
        </li>
        <li>
          <strong>Its range</strong> comes from a test of the same method on the 2011 to 2016 ward
          changes. With each province held out in turn, 90.0% of 3,201 wards fell inside it. It was
          too narrow in the Northern Cape (68.7%), in the Western Cape (79.5%) and, in the other
          provinces, for wards with a figure under 5,000 (74.5%). We do not know that 90% of 2026
          wards fall inside their range.
        </li>
        <li>
          <strong>The model estimate</strong> uses the same models as the 2020 wards, run on the
          new shapes. 50 wards have none, because they span areas that every model was partly
          trained on.
        </li>
        <li>
          <strong>Accuracy on the 2026 wards cannot be tested</strong>, because no official 2022
          figure exists for them. One check compared municipal sums before and after the change:
          121 of 127 municipalities stayed within 10%, one more than the pass mark needed. That
          shows the model is consistent. It does not show that it is accurate.
        </li>
      </ul>
      <p>
        These figures are for planning services. They are not for ward delimitation, election
        results or claims about a party. Daniel de Kadt and Lethokuhle Sikosana{' '}
        <a className="link" href="https://ddekadt.com/elections/sa-2026/">
          moved the same Stats SA figures
        </a>{' '}
        by another method before this project did.
      </p>
    </>
  )
}
