# Flutter / Web Screen & Feature → Event Inventory

Maps primary customer surfaces to allowlisted analytics events.
Primary runtime: Flutter (Android/iOS/Flutter Web at `https://app.befood.com.bd`).

| Area | Screen / feature | Events |
|------|------------------|--------|
| Home | Home feed | `home_viewed`, `screen_view`, `package_card_impression`, `home_cta_clicked`, `tap_for_balance` |
| Packages | List / card | `package_list_viewed`, `package_card_impression`, `subscribe_clicked` |
| Packages | Detail | `package_view` |
| Packages | Menu | `package_menu_viewed`, `scroll_depth` |
| Subscribe | Confirm flow | `subscribe_started`, `subscription_method_selected`, `subscription_confirmed_clicked` (+ `flow_id`) |
| Subscribe | Success | server `subscription_completed` |
| Wallet | Wallet hub | `wallet_opened` |
| Wallet | Recharge steps | `recharge_started`, `recharge_amount_selected`, `recharge_method_selected`, `recharge_submitted`, `payment_number_copied` (+ `flow_id`) |
| Meals | Preference / skip / on-off | `meal_preference_updated`, `meal_skipped`, `meal_on`, `meal_off` |
| Test meal | Funnel | `test_meal_started`, `test_meal_submitted` (+ server `test_meal_completed`) |
| Guest meal | Funnel | `guest_meal_started`, `guest_meal_submitted` (+ server `guest_meal_ordered`) |
| Support | Inbox / chat | `inbox_opened`, `support_opened`, `support_conversation_started`, `support_message_sent` (no body) |
| Profile | Profile / settings / referral | `profile_opened`, `profile_updated`, `settings_opened`, `referral_shared` |
| Auth | Login / register | `login_started`, `registration_started` (+ server success events) |

Session rules: 30-minute inactivity timeout; durable session key across restart/refresh; logout clears session linkage while keeping installation id.
