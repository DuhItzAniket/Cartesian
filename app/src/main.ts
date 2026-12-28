import { mount } from "svelte";
import App from "./App.svelte";
import { settings } from "./appearance/settings.svelte.ts";
import "./style.css";

settings.apply();
mount(App, { target: document.getElementById("app")! });
