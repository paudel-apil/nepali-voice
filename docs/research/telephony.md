# Telephony research: a phone number for the Nepali voice agent

Researched 2026-11-21. Prices come from vendor pages fetched on that date. Where a price could not be found or confirmed, the text says so. Nothing has been bought or tested.

## TL;DR

**Primary: put a Nepali SIM on unconditional call forwarding to the free LiveKit US number.** Callers dial an ordinary +977 98x mobile number at the local rate. The SIM forwards each call (`**21*<US number>#`) to the one US local number every LiveKit Cloud plan includes for free. A dispatch rule then puts each caller in their own room, and the existing auto-dispatched agent joins.

- Monthly cost: **$0** for the number and the trunk, plus the SIM recharge.
- Per-minute cost: the SIM owner pays the forwarded leg at the rate for calling the USA. On Ncell that is **Rs 2.52/min including tax** (Ncell public tariff), about US$0.02.
- Setup is about 30 minutes and needs no hardware and no KYC beyond the SIM you already own.
- The catch: the Build plan allows only **50 inbound minutes a month** on LiveKit numbers, and that is a hard cap. When you outgrow it, point the forward at a $1.15/mo Twilio US or Canada DID over SIP instead. Third-party SIP gets **1,000 free minutes a month** on Build.
- **Not yet verified:** whether Ncell or NTC prepaid lets you forward to an international number. Test that first (see "Open questions").

**Fallback (if international forwarding is blocked): publish the LiveKit US number itself and keep the browser link.** Calling the USA is the cheapest international destination from Nepal: Ncell Rs 2.52/min, NTC about Rs 1.75–2.54/min (see table sources). The caller pays that rate and you pay $0. The browser link (LiveKit Agents Playground or your own token page) stays the zero-cost option for anyone with data.

**A real +977 DID delivered over SIP is not cheaply available.**

- Twilio and Plivo sell no voice-capable Nepal numbers.
- Telnyx offers Nepal **toll-free only**, with KYC.
- The resellers that sell Nepal toll-free start at **$61.95/month**, can take up to 3 months to activate, and in at least one case can only be reached from NTC subscribers.
- Nepal Telecom's own toll-free or SIP PBX services need a registered Nepali company (PAN, registration and so on).

The only cheap way to get a +977 number on the agent is a SIM you control: forward it (primary), or later put it in a GSM gateway inside Nepal (see option 4).

## Comparison table

### Real +977 numbers

| Provider / route | +977 available? | Monthly | Per-min (inbound) | KYC | Works with LiveKit SIP? | Sources |
|---|---|---|---|---|---|---|
| **Twilio** | **No** voice numbers ("we don't have voice enabled numbers in this locale") | n/a | n/a | n/a | n/a | [Twilio SIP trunking NP](https://www.twilio.com/sip-trunking/pricing/np), [Twilio voice NP](https://www.twilio.com/en-us/voice/pricing/np) |
| **Plivo** | **No** ("No inbound number types available") | n/a | n/a | n/a | n/a | [Plivo NP coverage](https://www.plivo.com/sip-trunking/coverage/np/) |
| **Telnyx** | **Toll-free only.** Local, national and mobile are not available. | Not published for NP (generic "from $1/mo"). Get a quote. | Not published | Name, business, phone; passport/ID (or company registration); worldwide address; service-usage description (docs 1, 2, 3, 18). Inbound stays off until verified. | Yes. Telnyx FQDN connection to LiveKit has an official guide. Paid Telnyx account required. | [Telnyx required docs](https://support.telnyx.com/en/articles/5469551-international-numbers-required-documents), [Telnyx NP page](https://telnyx.com/phone-numbers/nepal), [LiveKit Telnyx guide](https://docs.livekit.io/telephony/start/providers/telnyx/) |
| **United World Telecom / Global Call Forwarding** (same group) | Toll-free (+977 800/1800 …) | **from $61.95/mo** (one GCF page says $78.95). 5 plans with bundled minutes. | Extra per-min rate, not published | "Valid KYC documentation". Activation **up to 3 months**. | Forwards to "any VoIP/SIP system". You would point it at your LiveKit SIP URI (not tested). | [UWT NP](https://www.unitedworldtelecom.com/?p=10848), [GCF NP](https://www.globalcallforwarding.com/?p=39338) |
| **CommPeak** | Local, non-geographic and toll-free listed | Quote only | Quote only | Company name, registration no., address, representative's ID, proof of address. The page contradicts itself ("Nepal doesn't require documents"). | General SIP trunking product. Nepal delivery not described. | [CommPeak NP](https://commpeak.com/services/virtual-numbers-dids/coverage/nepal) |
| **AVOXI** | Listed. Types not confirmed. | Not published | Not published | "No special documentation requirements" | SIP trunking (Teams-oriented) | [AVOXI NP](https://www.avoxi.com/?p=11753) |
| **Freezvon** | Toll-free page exists but says "**not available for the region**". Notes the TFN is reachable from NTC fixed and mobile only. | n/a | n/a | n/a | Would forward to SIP/IP-PBX | [Freezvon NP](https://freezvon.com/toll-free/nepal) |
| **DIDWW, Didlogic, Zadarma, Sonetel, VoIP.ms** | **No Nepal listing found.** DIDWW's and Didlogic's pages do not list Nepal. Didlogic says its account managers can source "on request". Didlogic's and VoIP.ms's price pages returned 403. | n/a | n/a | n/a | n/a | [DIDWW coverage](http://www.didww.com/coverage-and-prices/coverage), [Didlogic local DIDs](https://didlogic.com/wp-content/uploads/llms_md/local-did-numbers.md) |
| **Nepal Telecom toll-free (1660-01-xxxxx)** | Yes (domestic) | Rs 1,000/mo incl. 400 min, plus Rs 1,000 registration | NTC voice tariff after 400 min, paid by the owner | **Registered Nepali business:** PAN, office registration letter, request letter | Not directly. It is delivered as an NTC landline, so you would need a local PBX or gateway bridging it to LiveKit. | [nepalitelecom.com toll-free](https://www.nepalitelecom.com/toll-free-number) |
| **Nepal Telecom SIP PBX** | Yes (company number on fibre) | Rs 3,000/mo (15 "sessions"), Rs 6,000 install, **Rs 50,000 deposit** (Rs 150,000 with ISD) | Landline call rates | Company registration, PAN/VAT, tax clearance, MOA/AOA, board minute, citizenship/passport | Unclear whether it is reachable over the internet. Probably delivered on NTC fibre, so it needs a local SBC/Asterisk bridging to LiveKit. | [nepalitelecom.com NTC SIP PBX](https://nepalitelecom.com/2018/12/ntc-sip-pbx-service-offices-multiple-phone-lines-single-number.html) |
| **NTC Easy Phone** (SIP account) | Unclear whether it has a dialable inbound number ("604xxxxx" account IDs) | Rs 50 registration (includes Rs 44 talk time) | Outbound tariff only is published | Citizenship copy and photo, in person at NTC | **Unknown.** LiveKit can't REGISTER, so it would need an Asterisk in the middle. Lead only. | [NTC Easy Phone tariff](https://www.ntc.net.np/tariff/easy-phone-call-tariff), [blog](https://www.nepalitelecom.com/2017/01/ntc-easy-phone-service-app-sip-voip-calls-cost-process-take.html) |

### Workarounds without a +977 DID, plus LiveKit's own number

| Route | +977 for caller? | Monthly | Per-min | KYC | LiveKit-compatible? | Sources |
|---|---|---|---|---|---|---|
| **LiveKit Phone Numbers (US)** | No (+1) | **1 US local number free on every plan.** Extra numbers $1.00/mo. Toll-free $2.00/mo (Ship+). | Build: **50 inbound min/mo included, hard cap**. Ship: 100 included, then $0.01/min. | None beyond a LiveKit account | Native. No inbound trunk needed. US-only, inbound-only. | [LiveKit pricing](https://livekit.com/pricing), [LiveKit Phone Numbers](https://docs.livekit.io/telephony/start/phone-numbers/), [quotas](https://docs.livekit.io/deploy/admin/quotas-and-limits/) |
| **Twilio US/CA local DID → LiveKit SIP** | No (+1) | $1.15/mo | $0.0085/min to receive on a local number (Twilio). Counts as LiveKit "third-party SIP minutes": 1,000 free on Build, then $0.004/min on Ship. | Minimal for US/CA | Yes (official guide) | [Twilio US](https://www.twilio.com/en-us/voice/pricing/us), [Twilio CA](https://www.twilio.com/en-us/voice/pricing/ca) |
| **Nepali SIM + call forwarding → US number** | **Yes** (ordinary 98x number) | SIM recharge only | Ncell to USA/Canada **Rs 2.52/min incl. tax**, paid by the SIM owner | Normal SIM registration | Yes. The call arrives on the LiveKit or Twilio number. | [Ncell intl rates](https://www.ncell.com.np/en/individual/rates-and-tariff/international-call-and-sms-rates), [CF charging rule](https://www.nepalitelecom.com/2018/01/activate-call-waiting-call-hold-call-forwarding.html) |
| **GSM gateway in Nepal (Nepali SIM) → LiveKit SIP** | **Yes** | $0 recurring beyond the SIM and internet. Hardware about $70–190 one-time. | $0 from the carrier for incoming mobile calls (not separately verified). LiveKit third-party SIP: 1,000 free min. | SIM in your name | Yes, but LiveKit has **no SIP REGISTER**. You need a gateway in peer/IP-trunk mode, or an Asterisk/FreeSWITCH in the middle. | [GoIP-1 price](https://www.e-wireless.gr/hybertone-goip-1-voip-gsm-gateway), [Yeastar TG100 retail](https://www.aztekcomputers.com/yst-tg100-1-port-gsm-gateway-yeastar/p), [LiveKit SIP features](https://docs.livekit.io/telephony/) |
| **WhatsApp Business number (can be your +977 SIM) → LiveKit WhatsApp connector** | Yes (WhatsApp call, not PSTN) | $0 platform | **User-initiated calls are free** (Meta) | Meta Business account, Cloud API token, webhook app. Production needs a **2,000/day messaging limit**. | Yes (LiveKit Cloud connector) | [LiveKit WhatsApp connector](https://docs.livekit.io/telephony/connectors/whatsapp/), [Meta calling pricing](https://developers.facebook.com/documentation/business-messaging/whatsapp/calling/pricing/), [Meta calling](https://developers.facebook.com/docs/whatsapp/cloud-api/calling) |
| **Browser link** | n/a | $0 | $0 (WebRTC; 5,000 free participant-min on Build) | None | Already works | [quotas](https://docs.livekit.io/deploy/admin/quotas-and-limits/) |

### All options ranked by monthly cost, then setup difficulty

| # | Option | Monthly | Variable cost | Difficulty | +977 for callers |
|---|---|---|---|---|---|
| 1 | Browser link (already built) | $0 | $0 | trivial | n/a |
| 2 | LiveKit free US number, callers dial +1 directly | $0 | Caller pays about Rs 1.75–2.54/min. You pay $0 up to 50 min/mo (Build), then the Ship plan. | very easy (10 min) | no |
| 3 | **Nepali SIM, forward to the free LiveKit US number (primary)** | $0 | You pay about Rs 2.52/min on Ncell. Capped at 50 min/mo on Build. | easy (30 min) | **yes** |
| 4 | Nepali SIM, forward to a Twilio $1.15 US/CA DID → LiveKit SIP trunk | $1.15 | Rs 2.52/min + $0.0085/min. LiveKit SIP free up to 1,000 min. | easy–medium (1–2 h) | **yes** |
| 5 | GSM gateway in Nepal → LiveKit SIP (via Asterisk if needed) | about $0 plus electricity and internet. Hardware about $70–190 once. | about $0 | medium–hard. Needs a person and a box in Nepal. Legal grey zone. | **yes** |
| 6 | WhatsApp Business (+977) → LiveKit WhatsApp connector | $0 | $0 for inbound | hard (Meta verification, webhook service, new code) | yes (WhatsApp only) |
| 7 | NTC toll-free 1660 + local bridge | about Rs 1,000/mo plus bridge hardware | NTC rates after 400 min | hard (company, PBX in Nepal) | yes (toll-free) |
| 8 | NTC SIP PBX + local SBC | Rs 3,000/mo + Rs 50k deposit | landline rates | hard (company) | yes |
| 9 | International +977 toll-free (UWT/GCF, Telnyx, CommPeak) | **$61.95+/mo** (Telnyx unknown) | extra per-min | medium. KYC, up to 3 months. | yes (toll-free, maybe NTC-only) |

## Details

### 1. International DID providers for +977

- **Twilio:** Nepal is a "no voice-enabled numbers" locale. The "$1.15/mo international numbers" figure on the Nepal voice page is the price of numbers *from other countries* when bought from a Nepal-context account. It is not a Nepal number. Termination *to* Nepal costs $0.2941/min (fixed) and $0.3044/min (mobile). [Twilio SIP trunking NP](https://www.twilio.com/sip-trunking/pricing/np)
- **Telnyx:** The marketing page claims "local Nepal numbers", but Telnyx's own requirements table lists Nepal as toll-free only, with documents 1, 2, 3 and 18. You can buy the number, but inbound stays disabled until numbering@telnyx.com verifies the documents, which takes a few working days. The public pricing pages show no Nepal price, so ask sales or check in the portal. A paid account is required to use Telnyx with LiveKit.
- **Toll-free caveats:**
  - Nepal's toll-free numbering changed in 2022. Domestic toll-free moved from 1660 to 1810, and international toll-free uses 1800 ([nepalitelecom.com](https://www.nepalitelecom.com/2022/04/toll-free-calls-to-any-network-now-free-nta-rules.html/page/2)). Vendors still advertise older formats (800, 1800).
  - Freezvon says the Nepal TFN is reachable only from NTC fixed and mobile, so Ncell users may not be able to call it.
  - UWT says these numbers can't be dialled from outside Nepal, so you couldn't test from abroad.
- **Plivo, DIDWW, Didlogic, Zadarma, Sonetel, VoIP.ms:** no evidence of Nepal inventory.
- **Bottom line:** there is no geographic or mobile +977 DID on any self-serve SIP platform that we could confirm.

### 2. Local Nepali options and VoIP legality

- **Nepal Telecom SIP PBX:** a company-only service with a Rs 50,000 deposit and Rs 3,000/month. The source doesn't say whether the SIP leg is exposed on the public internet. Assume it terminates on NTC fibre at your premises. Bridging it to LiveKit would then need an Asterisk/FreeSWITCH box on that fibre with internet access, sending INVITEs to `sip:<subdomain>.sip.livekit.cloud`.
- **NTC toll-free (1660):** Rs 1,000 registration and Rs 1,000/month including 400 minutes. It needs PAN and an office registration letter, and it is a landline product that needs the same local bridge.
- **Ncell:** no public SIP trunk, PRI or IP-centrex offer was found, only "Biz" postpaid mobile plans.
- **Local IVR/SIP resellers:** none with a published SIP-trunk product and price was found. Some IVR resellers exist, but they resell NTC lines.
- **Legality:**
  - Under the Telecommunications Act 2053 (1997), operating any telecom service needs an NTA licence ([ITU copy](https://www.itu.int/ITU-D/treg/Legislation/nepal/law.htm)).
  - NTA has declared OTT calls *to phone numbers* (Viber Out, Skype Out) illegal because they bypass legal international call landing ([nepalitelecom.com, 2021](https://www.nepalitelecom.com/2021/08/nta-terms-ott-calls-viber-out-skype-calls-to-mobile-landline-illegal.html/page/2)).
  - Police (CIB, with NTC and Ncell help) regularly arrest people running **SIM-box/VoIP gateways** for "call bypass". Examples are [Mar 2025](https://ekantipur.com/national/2025/03/14/en/1-person-arrested-for-calling-bypass-19-51.html) (VoIP gateways and 14 Ncell SIMs seized) and [Jan 2026](https://ekantipur.com/national/2026/01/02/en/royal-family-member-arrested-for-involvement-in-international-call-bypass-26-59.html).
  - Those cases terminate *international incoming* traffic onto local SIMs, which is the reverse of our use. Even so, a GSM gateway holding Nepali SIMs and connected to a foreign server is exactly the equipment profile the police look for.
  - A new telecom act with a "general" licence is being drafted ([ekantipur, Aug 2026](https://ekantipur.com/business/2026/08/07/en/preparations-underway-to-draft-new-telecommunications-act-with-three-types-of-licenses-45-19.html)).
  - Call forwarding from your own SIM is a normal carrier feature, billed by the carrier, so it carries no such risk.

### 3. Creative alternatives

**(a) GSM-to-SIP gateway or Android SIM-to-SIP**

- **Hardware:**
  - The GoIP-1 (1-port, 2G only) costs about €71–88 retail, or about $150 on eBay per older reports.
  - The Yeastar TG100 (1-port, 2G/3G, **no LTE**) costs $174–191 at US retailers and supports SIP peer mode.
  - LTE models (Yeastar TG LTE, Dinstar 4G) are needed long-term. Prices were not verified.
- **Network sunset:**
  - Ncell is finishing its **3G shutdown around Dec 2026** and keeps 2G for basic voice "during the transition" ([ekantipur, Nov 2026](https://ekantipur.com/business/2026/11/05/en/ncell-to-shut-down-3g-within-a-month-telecom-to-remove-1000-sites-in-current-fiscal-year-53-19.html)). Earlier reports mention a 2G sunset around 2027.
  - NTC is keeping **900 MHz 2G** for now ([nepalitelecom.com](https://nepalitelecom.com/nepal-telecom-ntc-shut-down-3g-network)).
  - So a 2G GoIP on an NTC SIM works today but has a limited life. An LTE gateway must support Nepali VoLTE, which is unverified.
- **LiveKit constraint:** LiveKit SIP **does not support SIP REGISTER** ([LiveKit SIP features](https://docs.livekit.io/telephony/)). The gateway must send INVITEs straight to `<subdomain>.sip.livekit.cloud`, in peer/IP-trunk mode with optional digest auth.
- **Practical setup:** most cheap gateways prefer to register, and NAT'd RTP is a common failure. Run a small **Asterisk/FreeSWITCH** next to the gateway:
  1. The gateway registers to Asterisk.
  2. Asterisk sends the INVITE to LiveKit with `auth_username`/`auth_password`.
  3. Asterisk uses `external_media_address` or STUN to handle NAT.
- **Android:** there is no mature app. [gsm2sip](https://github.com/pulpoff/gsm2sip) bridges GSM calls to Asterisk but needs a **rooted** phone, because non-rooted Android blocks capturing call audio. Not recommended.
- **Requirements:** a box, power and internet *in Nepal*, 24/7.

**(b) Call forwarding from a Nepali SIM**

- **Who pays:** under Nepali carrier practice, A pays to call B, and B pays as if calling C ([nepalitelecom.com](https://www.nepalitelecom.com/2018/01/activate-call-waiting-call-hold-call-forwarding.html)). Activation is free.
- **Codes:** `**21*<number>#` (all calls), `##21#` to cancel, `##002#` to cancel all.
- **Cost of the forwarded leg:**
  - Ncell to USA/Canada: Rs 2.52/min incl. tax. India Rs 5.06, UK Rs 14.58, most of the EU Rs 38–43.
  - NTC's official tariff page shows about Rs 1.75 for USA/Canada in an unlabelled column, while a comparison site shows Rs 2.54.
  - **The USA and Canada are by far the cheapest destinations from Nepal**, which also makes them the cheapest forwarding targets.
  - Both carriers now bill international calls in **60-second pulses**: NTC from 15 May 2026, Ncell from 18 Aug 2026 ([NTC](https://www.nepalitelecom.com/2026/05/nepal-telecom-60-second-pulse-international-calls.html), [Ncell](https://ekantipur.com/market/2026/08/19/en/60-second-pulse-rate-on-ncells-international-outgoing-calls-38-45.html)).
- **Unverified:**
  - whether prepaid SIMs may forward to international numbers;
  - whether the 60-second pulse applies to forwarded legs;
  - whether caller ID is passed through. The agent may see the SIM's number instead of the caller's.

**(c) Cheapest non-US DID countries**

- Twilio Canada local is $1.15/mo + $0.0085/min, the same as Twilio US. Telnyx advertises "from $1/mo" for local numbers, and its Canada price was not shown.
- Because of (b), **Canada is the only non-US country worth considering**: it costs the same from Nepal (Ncell "Canada & USA" Rs 2.52).
- Any European DID would cost callers or forwarders Rs 14–43/min.
- India DIDs would be Rs 5/min, but Indian VoIP DIDs carry heavy KYC (not researched further).
- **Recommendation:** don't buy a non-US DID. The free LiveKit US number, or a $1.15 Twilio US/CA number, is cheapest end to end.

**(d) LiveKit Phone Numbers**

- **Coverage:** US-only and inbound-only ("Support for additional countries is coming in a future release").
- **Pricing:** 1 free US local number on every plan. Extra US local numbers are $1.00/mo, and US toll-free is $2.00/mo with $0.02/min (Ship+).
- **Build (free) plan:** 50 US-local inbound minutes and 1,000 third-party SIP minutes a month. Build allowances are **hard caps**, so calls fail after the cap rather than being billed. They reset on the 1st of each month.
- **Ship ($50/mo):** 100 LiveKit-number minutes (then $0.01/min) and 5,000 third-party SIP minutes (then $0.004/min).
- **No inbound trunk is needed for LiveKit numbers.** You create a dispatch rule and attach it to the number.
- Sources: [pricing](https://livekit.com/pricing), [phone numbers](https://docs.livekit.io/telephony/start/phone-numbers/), [quotas](https://docs.livekit.io/deploy/admin/quotas-and-limits/).

**(e) Zero-cost and app options**

- **Browser:** the agent already works over WebRTC. Build includes 5,000 WebRTC participant-minutes, or use the LiveKit Agents Playground.
- **WhatsApp:**
  - LiveKit has a first-party **WhatsApp connector** (LiveKit Cloud only).
  - **User-initiated WhatsApp calls are free** under Meta's pricing.
  - The business number can be your own Nepali SIM, re-registered on the WhatsApp Cloud API, which gives callers a +977 identity in WhatsApp.
  - **Costs of this route:** a Meta Business app, a webhook service that hands Meta's SDP offer to LiveKit's `AcceptWhatsAppCall`, and new code in this repo.
  - Production calling requires a **2,000-recipient daily messaging limit**, which in practice means Meta business verification. Sandbox and test numbers are exempt.
  - Meta's page does not list Nepal explicitly. It says user-initiated calling works "in every location Cloud API is available".
  - Viber is more popular than WhatsApp in Nepal, and LiveKit has no Viber connector.

## Step-by-step LiveKit wiring

Field names and commands below come from the current LiveKit docs (rendered 2026-11-21): [inbound trunk](https://docs.livekit.io/telephony/accepting-calls/inbound-trunk/), [dispatch rule](https://docs.livekit.io/telephony/accepting-calls/dispatch-rule/), [CLI reference](https://docs.livekit.io/reference/developer-tools/livekit-cli/telephony/), [SIP API](https://docs.livekit.io/reference/telephony/sip-api/).

### Agent dispatch: what the repo does today

`agent/worker.py` uses `@server.rtc_session()` with **no `agent_name`**, which is *automatic dispatch*: the agent joins every new room. A dispatch rule therefore needs **no `room_config`**. The SIP room is created, and the worker is dispatched automatically.

LiveKit recommends explicit dispatch for SIP ("allows multiple agents within a single project"; [agent dispatch](https://docs.livekit.io/agents/server/agent-dispatch/)). If you switch, both of these must happen:

- set `@server.rtc_session(agent_name="nepali-agent")` in the worker;
- add `room_config.agents[].agent_name = "nepali-agent"` to the dispatch rule.

Don't change one without the other, or no agent will join. That is a code change, not done here.

### Step 0: install the CLI and authenticate

```bash
lk cloud auth                     # or: lk project add --url $LIVEKIT_URL --api-key ... --api-secret ...
lk project list --json            # "ProjectId": "p_abc123"  -> SIP URI is sip:abc123.sip.livekit.cloud
```

### Primary path (A): free LiveKit US number, with the Nepali SIM forwarding to it

1. Create a dispatch rule that gives each caller their own room. A LiveKit number needs no inbound trunk. Save this as `dispatch-rule.json`:

   ```json
   {
     "dispatch_rule": {
       "name": "nepali-agent-individual",
       "rule": {
         "dispatch_rule_individual": {
           "room_prefix": "call-"
         }
       }
     }
   }
   ```

   ```bash
   lk sip dispatch create dispatch-rule.json        # prints the rule ID, e.g. SDR_xxx
   # one-liner equivalent: lk sip dispatch create --name nepali-agent-individual --individual call-
   ```

   With explicit dispatch you would add `"room_config": {"agents": [{"agent_name": "nepali-agent"}]}` inside `dispatch_rule`.

2. Search for a number, then claim the free one:

   ```bash
   lk number search --country-code US --area-code 415 --limit 10
   lk number purchase --numbers +1415XXXXXXX
   lk number list
   ```

   Correction (2026-11-22, lk 2.20.1): passing `--sip-dispatch-rule-id` with the rule from step 1 fails with "is a catch all dispatch rule". A rule created without `--trunks` already applies to every number, so no attachment is needed. Calls to the claimed number reached the agent with this setup.

3. Test from any phone by dialling the +1 number. The agent should greet you.
4. On the Nepali SIM, dial `**21*+1415XXXXXXX#` (some networks want `**21*001415XXXXXXX#`) to forward all calls. Cancel with `##21#`. Call the SIM from another Nepali phone to test.
5. Watch the usage: 50 inbound minutes a month on Build, then calls fail until the 1st of the month or until you move to Ship.

### Scale-up path (B): a third-party DID (Twilio or Telnyx) on a LiveKit SIP inbound trunk

Use this when you need more than 50 minutes a month, or when a provider sells you a +977 toll-free number.

1. At the provider, point the number's origination or FQDN at `<subdomain>.sip.livekit.cloud`.
   - **Telnyx:** create an FQDN connection with `"inbound": {"ani_number_format": "+E.164", "dnis_number_format": "+e164"}` and TCP, add an FQDN pointing at the LiveKit endpoint on port 5060, then assign the number to the connection ([LiveKit Telnyx guide](https://docs.livekit.io/telephony/start/providers/telnyx/)).
   - **Twilio:** create an Elastic SIP trunk with the origination URI `sip:<subdomain>.sip.livekit.cloud`.
2. Create the inbound trunk. Save this as `inbound-trunk.json`:

   ```json
   {
     "trunk": {
       "name": "nepal-forward-trunk",
       "numbers": ["+1415XXXXXXX"],
       "krisp_enabled": true,
       "max_call_duration": "600s"
     }
   }
   ```

   ```bash
   lk sip inbound create inbound-trunk.json         # prints ST_xxx
   ```

   - `numbers` must be E.164 or a bare SIP username, never a full SIP URI.
   - `allowed_numbers` restricts callers.
   - `allowed_addresses` restricts source IPs, but it must be enabled by LiveKit support before it is enforced.
   - `max_call_duration` duplicates the worker's own cap and is optional. The duration-string JSON form follows protobuf conventions and is not shown verbatim in the docs.
3. Create the dispatch rule bound to that trunk:

   ```bash
   lk sip dispatch create dispatch-rule.json --trunks ST_xxx
   ```

### GSM gateway path (C), for reference

The gateway, or Asterisk in front of it, sends the INVITE to `sip:<sim-number-or-username>@<subdomain>.sip.livekit.cloud` over TCP or TLS. Because LiveKit can't accept REGISTER, use authentication on the trunk instead:

```json
{
  "trunk": {
    "name": "nepal-gsm-gateway",
    "numbers": ["+97798XXXXXXXX"],
    "auth_username": "gw-nepal",
    "auth_password": "<long-random>"
  }
}
```

Bind the same individual dispatch rule with `--trunks <id>`. On the CLI you can pass the credentials as `--auth-user` and `--auth-pass` instead of putting them in the file.

### Optional: tell phone callers apart in the agent

SIP callers have `participant.kind == rtc.ParticipantKind.PARTICIPANT_KIND_SIP`, and the caller's number is in `participant.attributes["sip.phoneNumber"]` ([workflow doc](https://docs.livekit.io/telephony/accepting-calls/workflow-setup/)). Phone audio is 8 kHz narrowband G.711. 8000 Hz is already in `SUPPORTED_SAMPLE_RATES` (`app/services/asr_service.py`), but how accurate the ASR is on narrowband phone audio is untested.

## Risks and legal notes

- **Free-tier hard caps:** at 50 LiveKit-number minutes a month (Build), calls *fail* instead of being billed. The worker's `max_call_duration_s` helps. Anyone who learns the number can burn through the minutes.
- **Forwarding cost exposure:** every forwarded minute is billed to the SIM owner at the international rate, in 60-second pulses. A robocaller or prank caller costs real money. Keep the agent's hard call limit low and watch the balance.
- **International forwarding may be blocked** on prepaid, or allowed only on postpaid. This is unverified.
- **Latency:** forwarded calls go Nepal → international carrier → US PSTN → LiveKit US region → your agent worker and GPU server. Expect noticeably more round-trip delay than the browser path. Region pinning can't help, because the call enters in the US.
- **GSM gateways in Nepal are a legal grey zone.** The Telecommunications Act requires licences for telecom services, NTA treats OTT-to-PSTN calling as bypass, and police actively seize VoIP gateways holding Ncell or NTC SIMs. Inbound-only use of your own SIM is not the classic bypass pattern, but it looks identical on the network, and carriers flag SIMs with machine-like call patterns. Only consider it for a small personal demo, ideally after asking NTA or the carrier. Imported telecom equipment may also need NTA type approval (not verified).
- **2G/3G sunset:** Ncell's 3G is ending around December 2026 and 2G later. Any 2G-only gateway has a limited life.
- **International toll-free numbers** may only be reachable from NTC subscribers, may take up to 3 months to activate, and cost at least $62/month. That is poor value for a hobby project.
- **WhatsApp route:** depends on Meta's policies, business verification and messaging-tier rules, which change often.
- **Price volatility:** Nepali international tariffs changed twice in 2026, and vendor pages disagree (for example NTC USA at Rs 1.75 versus Rs 2.54). Re-check before committing.

## Open questions for the user

1. Which SIM will be the public number, **Ncell or NTC, prepaid or postpaid?** Please test the primary plan now. Dial `**21*<any US number>#` and check that it's accepted, then call the SIM and confirm the forwarded leg is charged at about Rs 2.5/min.
2. How many minutes a month do you expect? Under 50, the free LiveKit number is enough. Up to about 1,000, use a Twilio $1.15 DID on a SIP trunk and stay on Build. Beyond that, budget for LiveKit Ship ($50/mo).
3. Is there someone in Nepal who could host a box 24/7 (power, internet, a SIM in their name), if you later want the GSM-gateway route with no per-minute cost?
4. Do you, or could you, have a registered Nepali company (PAN)? That unlocks the legally clean NTC toll-free (about Rs 1,000/mo) or SIP PBX routes.
5. Should callers' real numbers reach the agent (`sip.phoneNumber`)? With forwarding they may show as the SIM's number. That is untested.
6. Is WhatsApp calling acceptable instead of ordinary phone calls for some users? It is free for callers and keeps a +977 identity, but needs Meta verification and new webhook code.
7. Lead not checked: does NTC **Easy Phone** (a SIP account for Rs 50) come with an inbound-dialable number that can be used from abroad? If so, an Asterisk relay could make it a cheap, carrier-sanctioned +977 SIP endpoint. Ask at an NTC counter.
