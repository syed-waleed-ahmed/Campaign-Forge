import { useAudiences } from "../api/audiences";
import { ProfileList } from "../components/profiles/ProfileList";

export function Audiences() {
  return (
    <ProfileList
      word="audience"
      path="/audiences"
      query={useAudiences()}
      line={({ profile }) => ({ name: profile.name, about: profile.description })}
      empty="An audience describes the people that several campaigns speak to. A brief can take its text over."
    />
  );
}
