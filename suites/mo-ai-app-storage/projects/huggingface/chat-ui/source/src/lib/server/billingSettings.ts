import { userSettings } from "$lib/server/userSettings";
import { authCondition } from "$lib/server/auth";

/** Load the signed-in user's billing choice for routes outside conversation generation. */
export async function loadBillingSettings(locals: App.Locals): Promise<void> {
	if (!locals.user) return;
	const settings = await userSettings.findOne(authCondition(locals), {
		projection: { billingOrganization: 1, billingResourceGroup: 1 },
	});
	locals.billingOrganization = settings?.billingOrganization;
	locals.billingResourceGroup = settings?.billingResourceGroup;
}
