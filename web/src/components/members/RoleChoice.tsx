import { useId } from "react";
import { ROLES, type Role } from "../../lib/may";

/** The roles with what each one may do. */
export function RoleChoice({ value, onChange }: { value: Role; onChange: (role: Role) => void }) {
  const id = useId();
  return (
    <fieldset className="roles">
      <legend>Role</legend>
      {ROLES.map(({ role, name, about }) => (
        <label key={role}>
          <input
            type="radio"
            name={id}
            checked={value === role}
            onChange={() => onChange(role)}
            aria-describedby={`${id}-${role}`}
          />
          <span>
            {name}
            <span className="sub" id={`${id}-${role}`}>
              {about}
            </span>
          </span>
        </label>
      ))}
    </fieldset>
  );
}
