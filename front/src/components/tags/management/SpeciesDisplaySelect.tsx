import { useState } from "react";
import toast from "react-hot-toast";

import api from "@/app/api";
import { useAuth } from "@/components/auth/AuthContext";
import { SELECT_CLASS } from "@/components/tags/management/TagsTab";
import type { SpeciesDisplay } from "@/types";
import { SPECIES_DISPLAY_OPTIONS } from "@/utils/speciesNames";

/**
 * How bat species tags are shown to this user (the tags store the taxonomy code).
 *
 * Search finds a bat by any of its names. Merged classes and genera have no German
 * or English name and show their scientific name.
 */
export default function SpeciesDisplaySelect() {
  const { user, updateUser } = useAuth();
  const [saving, setSaving] = useState(false);
  if (user == null) return null;

  const choose = async (display: SpeciesDisplay) => {
    if (display === user.species_display) return;
    setSaving(true);
    try {
      updateUser(await api.auth.updateMe({ species_display: display }));
    } catch {
      toast.error("Could not save the setting");
    } finally {
      setSaving(false);
    }
  };

  return (
    <label
      className="flex items-center gap-2 text-sm text-stone-600 dark:text-stone-400"
      title="How bat species are shown in tags, filters and pickers. Search finds a bat by any of its names. Merged classes and genera have no German or English name and show their scientific name."
    >
      Show bats as
      <select
        className={SELECT_CLASS}
        value={user.species_display}
        disabled={saving}
        onChange={(event) => void choose(event.target.value as SpeciesDisplay)}
      >
        {SPECIES_DISPLAY_OPTIONS.map((option) => (
          <option key={option.value} value={option.value}>
            {option.label} ({option.example})
          </option>
        ))}
      </select>
    </label>
  );
}
