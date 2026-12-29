import { useBrands } from "../api/brands";
import { ProfileList } from "../components/profiles/ProfileList";

export function Brands() {
  return (
    <ProfileList
      word="brand"
      path="/brands"
      query={useBrands()}
      line={({ profile }) => ({ name: profile.name, about: profile.voice })}
      empty="A brand holds the voice, the banned words and the required sentences. A campaign that uses it gets texts that follow them."
    />
  );
}
