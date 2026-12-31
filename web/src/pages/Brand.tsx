import { useParams } from "react-router";
import { BRANDS, type Brand, FOLLOW_BRANDS, brandsApi, useBrand } from "../api/brands";
import { BrandFields } from "../components/brands/BrandFields";
import { WebsiteDraft } from "../components/brands/WebsiteDraft";
import { WordSuggestions } from "../components/learning/WordSuggestions";
import { BrandDetails, OnlyEditors } from "../components/members/Details";
import { ProfileEditor, ProfilePage, type ProfileType } from "../components/profiles/ProfileEditor";
import { PageTitle } from "../components/ui";
import { type BrandForm, brandForm, brandProblems, brandProfile, fitsBrand } from "../lib/brand";
import { useMayWrite } from "../lib/may";
import { count } from "../lib/text";
import "../components/brands/brands.css";

const TYPE: ProfileType<Brand, BrandForm> = {
  word: "brand",
  path: "/brands",
  key: BRANDS,
  shownIn: FOLLOW_BRANDS,
  name: (brand) => brand.profile.name,
  version: (brand) => brand.version,
  form: (brand) => brandForm(brand.profile),
  fits: fitsBrand,
  one: brandsApi.one,
  change: (brand, form) => brandsApi.change(brand.id, brand.version, brandProfile(form)),
  remove: brandsApi.remove,
  onChange: (campaigns) =>
    `${count(campaigns, "campaign uses", "campaigns use")} it. A change marks ` +
    `${campaigns === 1 ? "its" : "their"} texts until you generate again.`,
  onDelete: (campaigns) =>
    `${count(campaigns, "campaign uses", "campaigns use")} it. The texts stay, but you have to ` +
    "choose another brand, or none, before you generate again.",
};

export function NewBrand() {
  return (
    <>
      <PageTitle>New brand</PageTitle>
      <BrandEditor saved={null} />
    </>
  );
}

export function BrandPage() {
  const { brandId = "" } = useParams();
  return (
    <ProfilePage type={TYPE} profile={useBrand(brandId)}>
      {(brand) => <BrandEditor key={brandId} saved={brand} />}
    </ProfilePage>
  );
}

function BrandEditor({ saved }: { saved: Brand | null }) {
  if (!useMayWrite()) {
    return saved ? <BrandDetails brand={saved.profile} /> : <OnlyEditors what="a brand" />;
  }
  return (
    <ProfileEditor
      type={TYPE}
      saved={saved}
      start={brandForm(saved?.profile ?? {})}
      create={(form) => brandsApi.create(brandProfile(form))}
      above={({ untouched, onChange }) => (
        <WebsiteDraft empty={untouched} onDraft={(profile) => onChange(brandForm(profile))} />
      )}
      below={(brand, { untouched }) => <WordSuggestions brand={brand} unsaved={!untouched} />}
    >
      {({ form, checked, onChange }) => (
        <BrandFields
          form={form}
          problems={checked ? brandProblems(form) : {}}
          onChange={onChange}
        />
      )}
    </ProfileEditor>
  );
}
