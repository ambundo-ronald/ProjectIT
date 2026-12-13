import { mountVueIsland } from "@framework/ui/island";

import Page from "./project_summary.vue";

export const mount = (el, context) => mountVueIsland(el, { ...context, component: Page });
