// Odoo 20: the Chatter component moved to web_portal_project
import { Chatter } from "@mail/chatter/web_portal_project/chatter";
import { user } from "@web/core/user";
import { patch } from "@web/core/utils/patch";
import { useService, } from "@web/core/utils/hooks";
// Odoo 20 (Owl 3): useState() was replaced by proxy()
import { onMounted, proxy } from "@odoo/owl";

patch(Chatter.prototype, {
  setup() {
    super.setup();
    this.orm = useService("orm");
    this.access = proxy({ hide_log_notes: false, hide_send_mail: false, hide_schedule_activity: false });
    onMounted(async () => {
      var self = this;
      // Odoo 20: threadModel is a computed prop accessor
      let model = this.threadModel();
      let cid = user.activeCompany?.id;
      let userId = user.userId;
      if (cid && model) {
        await this.orm.call("access.management", "get_chatter_hide_details", [userId, cid, model])
          .then(function (result) {
            Object.assign(self.access, result)
          });
      }
    });
  },
});
