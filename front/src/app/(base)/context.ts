import { createContext } from "react";

import type { User } from "@/types";

const UserContext = createContext<User>({
  id: "",
  username: "",
  email: "",
  species_display: "scientific",
});

export default UserContext;
