import { collections } from "$lib/server/database";
import { UserSettingsStore } from "$lib/server/userSettingsStore";

export const userSettings = new UserSettingsStore(() => collections.settings, process.env.CHATUI_MATRIXONE_SETTINGS_URL);
