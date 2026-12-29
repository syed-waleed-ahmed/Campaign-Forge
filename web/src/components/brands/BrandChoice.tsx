import { Link } from "react-router";
import { useBrands } from "../../api/brands";
import type { Campaign } from "../../api/client";

/** Which brand the texts of a campaign follow. `saved` is the campaign's brand by now. */
export function BrandChoice({
  value,
  saved,
  onChange,
}: {
  value: string | null;
  saved: Campaign["brand"];
  onChange: (brand: string | null) => void;
}) {
  const brands = useBrands();
  const known = brands.data?.some((brand) => brand.id === value) ?? true;
  const gone = value !== null && !known;
  // While the list is loading, the saved choice still has a name.
  const name = brands.data ? "Deleted brand" : (saved?.name ?? "...");
  return (
    <div className="field">
      <label htmlFor="brand">Brand</label>
      <select
        id="brand"
        value={value ?? ""}
        aria-describedby="brand-hint"
        aria-invalid={gone ? true : undefined}
        onChange={(event) => onChange(event.target.value || null)}
      >
        <option value="">No brand</option>
        {value !== null && (gone || !brands.data) && <option value={value}>{name}</option>}
        {brands.data?.map((brand) => (
          <option key={brand.id} value={brand.id}>
            {brand.profile.name}
          </option>
        ))}
      </select>
      <p className={gone ? "error" : "hint"} id="brand-hint">
        {gone ? (
          "The brand of this campaign was deleted. Choose another one, or none."
        ) : (
          <>
            The texts follow its voice and its words. <Link to="/brands">Your brands</Link>
          </>
        )}
      </p>
    </div>
  );
}
