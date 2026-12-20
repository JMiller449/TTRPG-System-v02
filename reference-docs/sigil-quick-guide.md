# Sigils at the table

A sigil stores a spell on an item. If you carry the item, you can activate it without equipping it or knowing the spell.

## Use a sigil from Inventory

1. **Check the charge.** Find the item in **Inventory**. Each sigil holds one charge. A root sigil and its descendants form an **array**. If every sigil is charged (for example, **3/3**), skip to step 3.
2. **Charge empty sigils.** For each one, choose **Request imbuement**, select a caster or **NPC (GM chooses)**, then **Send request**. The caster opens **Imbuement requests**, checks the spell and mana cost, and selects **Imbue**. The GM handles NPCs.
3. **Activate the array.** Select **Activate** beside its name. You spend **1 AP and 0 mana**. Each sigil rolls once using its caster's stored values. Only this array loses its charges.
4. **Recharge or pass it on.** Repeat step 2 with the same spells. To transfer the item, select **Give item**, choose the new holder and confirm. Charges travel with the item. Pending requests are cancelled.

Only the caster needs to know the exact spell. The caster pays at least 1 mana per sigil. Each imbuement takes one minute at the table.

## Draw an inscription as the creator or GM

Only the designated creator and GM can open **Sigils**. Choose **Create sigil** and select an **Inscribed item**. Name the sigil, set its core diameter in meters and choose **Required spell**.

| Simple sigil | Composite sigil | Parent with two children |
| --- | --- | --- |
| One core holds one spell and rolls once. | The core is empty. All satellites share one spell and one roll. | Three spells roll separately and activate together for 1 AP. |

- **Add satellite** makes a composite. Choose **Spell for all satellites** once. Satellites must be smaller than the core. Drag one to rotate the evenly spaced set.
- **Add child** puts another spell inside the selected core. Select a child, then **Add sibling**, to place another under the same parent. Moving a parent moves its descendants.
- **Add root sigil** starts a separate array on the same item. Leave a small gap between circles. Only satellites may cross their own core.

Choose **Save configuration**, then request imbuement for each sigil.

## Optional custom activation

For a combined effect, choose **Configure custom activation** on the saved array. Keep the stored results, remove any effects you want to replace and type **@** in a formula to reuse a result. Select **Submit for GM approval**. The GM opens the pending inscription in **Sigils** and selects **Approve and create Action**.

See [Chip TTRPG System, §9.5, Sigil inscriptions](Chip_TTRPG_System.md#95-sigil-inscriptions).
