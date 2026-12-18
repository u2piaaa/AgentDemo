import { createRoot } from "react-dom/client";
import { GuestApp } from "./GuestApp";

const dark = matchMedia("(prefers-color-scheme: dark)");
const applyTheme = () => { document.documentElement.dataset.theme = dark.matches ? "dark" : "light"; };
applyTheme();
dark.addEventListener("change", applyTheme);
createRoot(document.getElementById("root")!).render(<GuestApp/>);
