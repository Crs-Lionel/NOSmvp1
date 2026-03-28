# Narrative OS Response Catalog

**Purpose:** Define the formal response asset taxonomy, channel-format support, and strategy templates used by the anti-narrative layer.

---

## 1. Asset Taxonomy

### Direct Publish Assets

- `social_post`
  - Purpose: short-form public rebuttal
  - Channels: Twitter, Telegram, Reddit, Webhook, Email
- `thread`
  - Purpose: multi-part explanatory response
  - Channels: Twitter, Reddit, Webhook, Email
- `statement`
  - Purpose: formal official response or spokesperson-safe public statement
  - Channels: Webhook, Email
- `article`
  - Purpose: long-form statement or owned-channel rebuttal
  - Channels: Webhook, Reddit, Email
- `whatsapp`
  - Purpose: compact peer-forward message
  - Channels: WhatsApp, Telegram, Email

### Briefing Assets

- `briefing`
  - Purpose: internal analyst or executive briefing package
  - Channels: Email, Webhook
- `faq_sheet`
  - Purpose: recurring-question clarification sheet for operators, spokespeople, or support teams
  - Channels: Email, Webhook

### Production Brief Assets

- `image_prompt`
  - Purpose: image-generation workflow brief
  - Channels: Webhook, Email
- `audio_script`
  - Purpose: voice or broadcast production script
  - Channels: Webhook, Email
- `video_script`
  - Purpose: spokesperson or rendered-video workflow brief
  - Channels: Webhook, Email

---

## 2. Strategy Templates

- `rebuttal`
  Directly counter false or misleading claims with evidence.
- `reframing`
  Shift interpretation without amplifying the hostile frame.
- `inoculation`
  Prepare the audience against predictable future manipulations.
- `clarification`
  Resolve ambiguity with clear explanatory language.
- `escalation_dampening`
  Reduce outrage velocity and lower conflict acceleration.

---

## 3. Product Use

- Use direct-publish assets when the channel can carry the content immediately.
- Use briefing assets when the next consumer is an analyst, operator, or executive.
- Use production-brief assets when a downstream AI or human media workflow will materialize the final asset.

This catalog is exposed through `/api/v1/responses/catalog` and reflected in deployment preflight guidance.
