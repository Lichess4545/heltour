# Changelog

Rendered by [git-cliff](https://git-cliff.org) from the conventional commits
behind each tag. `release` rewrites this file in full on every release, so an
edit made here is lost — edit the commit messages instead.

## v2.13.2 — 2027-01-02

### Tooling

- **api**: Update the v2 API to more closely follow google's AIP ([#863](https://github.com/Lichess4545/heltour/pull/863)) ([46ccabe](https://github.com/Lichess4545/heltour/commit/46ccabebb1deca452cd63e82c60c8447803a3ffb))

## v2.13.1 — 2027-01-01

### Fixes

- **api**: accept the stored result again in a strict pairing update ([#842](https://github.com/Lichess4545/heltour/pull/842)) ([8f96055](https://github.com/Lichess4545/heltour/commit/8f960554dff54682fe5e16cef2f75ac4360940ad))
- **ratings**: store historical ratings by player ([#859](https://github.com/Lichess4545/heltour/pull/859)) ([649e264](https://github.com/Lichess4545/heltour/commit/649e2647f9c5356920ee1ad52bfb78ca045884ec))

## v2.13.0 — 2027-01-01

### Features

- **docs**: using scalar to serve up tasty api documentation ([af6cfb6](https://github.com/Lichess4545/heltour/commit/af6cfb63a530f6502d8b3cc6524850063194a112))

## v2.12.0 — 2026-12-31

### Features

- **api**: v2 games api ([#858](https://github.com/Lichess4545/heltour/pull/858)) ([a6d2178](https://github.com/Lichess4545/heltour/commit/a6d2178419d4eb17de8526f513876c3f636ca5d0))

## v2.11.0 — 2026-12-29

### Features

- restore the chat contact link on player profiles (#852) ([#853](https://github.com/Lichess4545/heltour/pull/853)) ([5e4ce9f](https://github.com/Lichess4545/heltour/commit/5e4ce9f906f58d7a1479255a068916e1dca96295))

### Fixes

- malformed autostart links ([#856](https://github.com/Lichess4545/heltour/pull/856)) ([56e443a](https://github.com/Lichess4545/heltour/commit/56e443a6c08fc73526b57dda9966f1a49da0f004))

## v2.10.0 — 2026-12-22

### Features

- add prometheus metrics ([#847](https://github.com/Lichess4545/heltour/pull/847)) ([f79b38a](https://github.com/Lichess4545/heltour/commit/f79b38a7fffa81e124c8d874bc48b7cc3eca6e3b))

### Fixes

- add coreutils to the web and apiworker commands ([#850](https://github.com/Lichess4545/heltour/pull/850)) ([6e3500c](https://github.com/Lichess4545/heltour/commit/6e3500ccf80a9ea1b6b23f5b529bdbcb4a551710))

## v2.9.1 — 2026-12-21

### Tooling

- Improve logging by removing sensitive data, making it structured ([#846](https://github.com/Lichess4545/heltour/pull/846)) ([78f97d0](https://github.com/Lichess4545/heltour/commit/78f97d02862fe8b62f32926e5ba227fa05c896c2))

## v2.9.0 — 2026-12-21

### Features

- announce the heltour version in a status channel on start ([#845](https://github.com/Lichess4545/heltour/pull/845)) ([7002639](https://github.com/Lichess4545/heltour/commit/7002639e4653359332e6340ab693a551cd95bc49))

## v2.8.2 — 2026-12-21

### Tooling

- **zulip**: invite as members ([#844](https://github.com/Lichess4545/heltour/pull/844)) ([b8a6daf](https://github.com/Lichess4545/heltour/commit/b8a6daf34fcca84b32f0e01eba4ead1ca5ffa7cf))

## v2.8.1 — 2026-12-21

### Tooling

- **deploy**: deploy production 2.8.0 ([d7188f1](https://github.com/Lichess4545/heltour/commit/d7188f1a50bfdff6da2db9925c798429855daeb9))
- **ci**: new release process ([#843](https://github.com/Lichess4545/heltour/pull/843)) ([5242ba7](https://github.com/Lichess4545/heltour/commit/5242ba75f40f98c509d9c0010089fb60b2bbbcbd))

## v2.8.0 — 2026-12-20

### Features

- **api**: support email lookup endpoints for account linking by arboters ([#831](https://github.com/Lichess4545/heltour/pull/831)) ([e6b4beb](https://github.com/Lichess4545/heltour/commit/e6b4bebd85237b192c8c1fc3aedf0c40c45877fc))
- zulip ([#830](https://github.com/Lichess4545/heltour/pull/830)) ([fe36afa](https://github.com/Lichess4545/heltour/commit/fe36afadf894a58d2d4b925dedaa88b352560ac1))
- move team generation to a celery task ([#771](https://github.com/Lichess4545/heltour/pull/771)) ([68f6628](https://github.com/Lichess4545/heltour/commit/68f66282ee0cbf675eb3416d8ecb7c5d8be6cf43))
- log post-data ([#717](https://github.com/Lichess4545/heltour/pull/717)) ([04eebc3](https://github.com/Lichess4545/heltour/commit/04eebc307b5a319f7c7d082f50bf08c061914de1))
- notify mods on availability changes ([#780](https://github.com/Lichess4545/heltour/pull/780)) ([2d443b4](https://github.com/Lichess4545/heltour/commit/2d443b42d3c0325cc2bf04463bab0af23b759341))
- use id instead of name for userlinks where easily possible ([#839](https://github.com/Lichess4545/heltour/pull/839)) ([b2d6ecd](https://github.com/Lichess4545/heltour/commit/b2d6ecd5291a7923eb048e9e10227986e6baadce))
- send a notification for pairing byes ([#781](https://github.com/Lichess4545/heltour/pull/781)) ([1c41372](https://github.com/Lichess4545/heltour/commit/1c413725a5511c188a89db6d6e306badcaf1b819))
- **api**: read and link players' chat accounts in api v2 ([#841](https://github.com/Lichess4545/heltour/pull/841)) ([1e7d90a](https://github.com/Lichess4545/heltour/commit/1e7d90a00f0f78b952462fd57e01f16c9d3c8329))

### Fixes

- shush test output ([#827](https://github.com/Lichess4545/heltour/pull/827)) ([553ac49](https://github.com/Lichess4545/heltour/commit/553ac4968f82ae6bb862666901a87a347e5e4fc3))
- send dev celery tasks to the queue the worker consumes ([#837](https://github.com/Lichess4545/heltour/pull/837)) ([0964d6c](https://github.com/Lichess4545/heltour/commit/0964d6cfe5b82b8640600b0c02054c03f34f61ef))
- in tests, mock all the chat stuff, everywhere ([#829](https://github.com/Lichess4545/heltour/pull/829)) ([4608d7b](https://github.com/Lichess4545/heltour/commit/4608d7babfa78ee4bdd98d10508adec16f5e42fd))
- bug in automod tests ([#778](https://github.com/Lichess4545/heltour/pull/778)) ([9e4f0b4](https://github.com/Lichess4545/heltour/commit/9e4f0b49686bb31a724a2d099fc15896eae9cd9f))
- reproducibly create team channels ([#696](https://github.com/Lichess4545/heltour/pull/696)) ([55f2b1b](https://github.com/Lichess4545/heltour/commit/55f2b1b288fd660f72f11a30d115235fad0ead09))
- remove spreadsheet.py ([#833](https://github.com/Lichess4545/heltour/pull/833)) ([7cf0de0](https://github.com/Lichess4545/heltour/commit/7cf0de0cb905062d717063cea4053e883df3e550))
- remove pre-python 3.10 typing ([#828](https://github.com/Lichess4545/heltour/pull/828)) ([914ebd5](https://github.com/Lichess4545/heltour/commit/914ebd5567ec42c0a90d80fa89aca9da86db5455))

### Tooling

- **deploy**: deploy production 2.7.0 ([fd85c1c](https://github.com/Lichess4545/heltour/commit/fd85c1cbd7fa0a4bb1249120b040e3154dd28fb6))
- **deps**: bump pyasn1 from 0.6.4 to 0.6.5 ([#817](https://github.com/Lichess4545/heltour/pull/817)) ([9443622](https://github.com/Lichess4545/heltour/commit/9443622e1373aea09388c94d5e0450e661eb7eac))

## v2.7.0 — 2026-11-09

### Features

- add v2 leagues API endpoints ([#822](https://github.com/Lichess4545/heltour/pull/822)) ([305f9eb](https://github.com/Lichess4545/heltour/commit/305f9ebacef9cca954fd06b6272caad55323e3f1))
- add v2 rounds API endpoints with pairings ([#823](https://github.com/Lichess4545/heltour/pull/823)) ([9b7e3b1](https://github.com/Lichess4545/heltour/commit/9b7e3b14667036103810d496776745ee8f8be80f))
- not-Zulip v2 ([#825](https://github.com/Lichess4545/heltour/pull/825)) ([d28dcc5](https://github.com/Lichess4545/heltour/commit/d28dcc591710981c02ce6c96ebfe54dda6e72115))

### Tooling

- **deploy**: deploy production 2.6.1 ([54986b2](https://github.com/Lichess4545/heltour/commit/54986b289ee0b298eed503b6c30dbee8aae2ccaa))
- **deps**: add Django REST Framework and a ruff and mypy checked api_v2 app ([#821](https://github.com/Lichess4545/heltour/pull/821)) ([0dc730e](https://github.com/Lichess4545/heltour/commit/0dc730ea597c91e1bc4da813fca810e0dc032081))

## v2.6.1 — 2026-11-02

### Fixes

- **pairings**: write unallocated full-point byes as F in the JaVaFo TRF ([#820](https://github.com/Lichess4545/heltour/pull/820)) ([e76a24b](https://github.com/Lichess4545/heltour/commit/e76a24b2534b80fedabcb2b7e3bc27b564332e32))

### Tooling

- **deploy**: deploy production 2.6.0 ([656a07e](https://github.com/Lichess4545/heltour/commit/656a07e43f60d20d89fe68b37565ab280577a1fd))

## v2.6.0 — 2026-10-31

### Features

- add a v2 API endpoint to test a token ([#816](https://github.com/Lichess4545/heltour/pull/816)) ([b1eeeda](https://github.com/Lichess4545/heltour/commit/b1eeeda22b9a516193643d8f99c8c5ff4d134ce8))

### Performance

- **teamgen**: rescore only the two swapped teams when testing a swap ([#810](https://github.com/Lichess4545/heltour/pull/810)) ([6543658](https://github.com/Lichess4545/heltour/commit/654365848ec9771fa3d72229a02025be4c693dff))

### Tooling

- **deploy**: deploy production 2.5.0 ([9b546c3](https://github.com/Lichess4545/heltour/commit/9b546c3f6e29b4b49079ab5b67ad9730b03017d0))

## v2.5.0 — 2026-10-29

### Features

- improve APIs so that arboters can assume less about how the leagues work ([#814](https://github.com/Lichess4545/heltour/pull/814)) ([3d48536](https://github.com/Lichess4545/heltour/commit/3d48536d3f9cf3070a130c2de13a0982fee80344))

### Fixes

- restore prior-season podium highlights in lonewolf standings ([#804](https://github.com/Lichess4545/heltour/pull/804)) ([7e51e13](https://github.com/Lichess4545/heltour/commit/7e51e131a514f7a6f20f1374b662053df20d664a))
- more /game/ url fixes, for notify_players_game_started and tests ([#809](https://github.com/Lichess4545/heltour/pull/809)) ([fda62ec](https://github.com/Lichess4545/heltour/commit/fda62ec654dcefada5e447e3103b57ccab56a948))

### Tooling

- **deploy**: deploy production 2.4.3 ([1f974e3](https://github.com/Lichess4545/heltour/commit/1f974e39d07d4fea421f60efabb335537d6b9fa2))

## v2.4.3 — 2026-10-24

### Tooling

- **deploy**: deploy production 2.4.2 ([e0e44b5](https://github.com/Lichess4545/heltour/commit/e0e44b54065574161732f369f627b78f6823d910))
- security & CVE fixes ([#807](https://github.com/Lichess4545/heltour/pull/807)) ([186b15c](https://github.com/Lichess4545/heltour/commit/186b15ccc6d0ef9616ed593152d88323b7b85a8b))

## v2.4.2 — 2026-10-24

### Fixes

- update lichess game urls to /game/ ([#806](https://github.com/Lichess4545/heltour/pull/806)) ([6804f6d](https://github.com/Lichess4545/heltour/commit/6804f6d50694e1e1a1d56e046ec5ecff46f1ea06))

### Tooling

- **deploy**: deploy production 2.4.1 ([d8ebf21](https://github.com/Lichess4545/heltour/commit/d8ebf21af1cfe7c8517e2bfca7626dc760a3d82d))

## v2.4.1 — 2026-10-10

### Fixes

- remove cachebuster qs for base path urls ([c90fb9f](https://github.com/Lichess4545/heltour/commit/c90fb9fb605afe8af89a6598133979a0f44a7c03))

### Tooling

- **deploy**: deploy production 2.4.0 ([88eb187](https://github.com/Lichess4545/heltour/commit/88eb187bbefde077c283261a4f0e44a5a54f485e))

## v2.4.0 — 2026-10-09

### Features

- add ratings to api.get_season_games ([96843de](https://github.com/Lichess4545/heltour/commit/96843de5ecd13ed22a90d1123577ef5686fc5f96))
- discourage players with slack-linked accounts from using the contact page more strongly ([290391f](https://github.com/Lichess4545/heltour/commit/290391f01a7c9b7f59d995fc1c4c88ab2381ca1f))

### Tooling

- **deploy**: deploy production 2.3.0 ([9a77733](https://github.com/Lichess4545/heltour/commit/9a7773375fcb3993dab5a0c0e752b883e44c3b04))
- **deploy**: deploy production 2.1.0 ([4c1ffda](https://github.com/Lichess4545/heltour/commit/4c1ffdac09b02c229cbe559ef40b71bcd5a9e35b))
- **deploy**: deploy production 2.3.0 ([679b84d](https://github.com/Lichess4545/heltour/commit/679b84dfe3dd619be90e349d07d45d7d73979c86))

## v2.3.0 — 2026-10-09

### Features

- make the get_roster api public ([#773](https://github.com/Lichess4545/heltour/pull/773)) ([f864f67](https://github.com/Lichess4545/heltour/commit/f864f6770962d2a150c36a8c471363bbb1fa9f70))
- when registering, try to guesstimate whether forcing a profile update makes sense ([#772](https://github.com/Lichess4545/heltour/pull/772)) ([34ea3c7](https://github.com/Lichess4545/heltour/commit/34ea3c78d53b20216796ac3d0f38b36432a58f13))

### Documentation

- rewrite the README to be shorter and easier to follow ([6b64953](https://github.com/Lichess4545/heltour/commit/6b64953b58c9c15915e56c52a6473e3f12951b82))

### Tooling

- **deploy**: deploy production 2.1.0 ([e55bad1](https://github.com/Lichess4545/heltour/commit/e55bad183b19704d1d252510a54ec5c31ae58ecd))

## v2.1.0 — 2026-10-09

### Features

- use django database celery backends ([a1a95f3](https://github.com/Lichess4545/heltour/commit/a1a95f3cfb75a0e1aefeeaca28e4c873d262d414))
- use the devenv to provide a development environment ([f5673f0](https://github.com/Lichess4545/heltour/commit/f5673f0a55c9dd3f45041b9d501712cc94f9a13d))
- **tournament**: add a seed_test_data command that seeds demo leagues ([#797](https://github.com/Lichess4545/heltour/pull/797)) ([dab1283](https://github.com/Lichess4545/heltour/commit/dab12839d3a411c71f70a6529bc31a63d1ac36e1))
- adding the deployed version to the footer and adding a deploy command ([44a9468](https://github.com/Lichess4545/heltour/commit/44a9468d4514e493c30944b0e3f37ca4722e78bf))

### Fixes

- stop logging successful Lichess messages as send failures ([c597ccc](https://github.com/Lichess4545/heltour/commit/c597ccca32aa4d831a56c14973f2293fbfc207f3))
- result is a json, not a simple string ([#729](https://github.com/Lichess4545/heltour/pull/729)) ([f39376f](https://github.com/Lichess4545/heltour/commit/f39376fd46a6b7ea24adb037cbf73e13c10d77ef))

### Tests

- PlayerProfileView tests ([307ca2d](https://github.com/Lichess4545/heltour/commit/307ca2d70140cb0ee22170d63a2a943209fb1752))
- more tests for notify.py ([#735](https://github.com/Lichess4545/heltour/pull/735)) ([8b62f45](https://github.com/Lichess4545/heltour/commit/8b62f45cb80827e653c4f2637f105717c2f91597))
- more automod tests ([#697](https://github.com/Lichess4545/heltour/pull/697)) ([5f3e209](https://github.com/Lichess4545/heltour/commit/5f3e209b1b0a5ec9ce9a9a9b5f5673e7f3b4c5b9))

### Tooling

- refactor the stack to have per service secrets and remove staging. ([c34d480](https://github.com/Lichess4545/heltour/commit/c34d480ddb91003630e34a1bd9952ee27a30e1f1))
- remove the bare-metal deploy ([#795](https://github.com/Lichess4545/heltour/pull/795)) ([d5a1ba2](https://github.com/Lichess4545/heltour/commit/d5a1ba2ec5a3e6e26769747672c79393b664141f))
- **deps**: bump python dependencies with security fixes ([f082b00](https://github.com/Lichess4545/heltour/commit/f082b007a6f4537d78f4ce86eac607d0ba03a5b7))
- add a slightly reworded version of the lichess/ghostty ai-policy ([c6b8a45](https://github.com/Lichess4545/heltour/commit/c6b8a45360568457107c430c542b509d62483aca))
- use devenv allocated ports properly  ([41d92a1](https://github.com/Lichess4545/heltour/commit/41d92a1d040f64fc867f13614c0af6d3c1e950c2))

### Other

- initial tests for the api ([32851f9](https://github.com/Lichess4545/heltour/commit/32851f974f3cb9656fabbf09c39c2a29aea27938))

## v2.0.4 — 2026-10-08

### Fixes

- **deploy**: issue certificates through Traefik's DNS challenge resolver ([#790](https://github.com/Lichess4545/heltour/pull/790)) ([ac8823b](https://github.com/Lichess4545/heltour/commit/ac8823b52ea3e0e893408c86626f4341bd005f83))

## v2.0.3 — 2026-10-08

### Fixes

- **deploy**: drop the web and caddy placement constraints ([#789](https://github.com/Lichess4545/heltour/pull/789)) ([0f7a6b2](https://github.com/Lichess4545/heltour/commit/0f7a6b222cd5309ed40f8d582946b93841877fee))

## v2.0.2 — 2026-10-08

### Fixes

- **release**: bump the production stack on stable releases ([dd75bb3](https://github.com/Lichess4545/heltour/commit/dd75bb336a543811ec0f9249082b1d2fb16beb5c))

## v2.0.1 — 2026-10-08

### Fixes

- **deploy**: route caddy through the shared Traefik on the frontend network ([0379edd](https://github.com/Lichess4545/heltour/commit/0379edd77b201110043bd163e0821ccb10d0c4d0))

## v2.0.0 — 2026-10-08

### Features

- new backup/restore scripts ([c152599](https://github.com/Lichess4545/heltour/commit/c15259915fd4639af339114b829fd1f1f667f4b4))
- **breaking** — use environment variables, and re-organize settings for new deployments ([0f876f3](https://github.com/Lichess4545/heltour/commit/0f876f3852d81ef289984c95db699405691401dc))
- build a nix container image and release it to ghcr.io ([47eb4e9](https://github.com/Lichess4545/heltour/commit/47eb4e9072766dcc51a3eab435895108ac452c7c))
- add production and staging swarm stacks deployed through Portainer ([8bd6928](https://github.com/Lichess4545/heltour/commit/8bd692863186b828100c3cc253ec6082702b0e65))

### Fixes

- switching to python3.9 ([1547079](https://github.com/Lichess4545/heltour/commit/1547079ae4c5e538c0d8563384914c4679e8db14))
- updated deps ([f36ff21](https://github.com/Lichess4545/heltour/commit/f36ff216acfd536d1479e6f9b7f8bab6b3fc2879))
- Add this setting ([850f502](https://github.com/Lichess4545/heltour/commit/850f502c1a7cbf39ae9c7ff68b517533b738cb3d))
- Must start with the scheme ([63c599d](https://github.com/Lichess4545/heltour/commit/63c599dc21a57b810decf123723e4844cc61139f))
- Updated poetry.lock ([b8b9004](https://github.com/Lichess4545/heltour/commit/b8b9004ea126c273037f758517eda4475a4b1b66))
- Fix storages setting ([4a486fa](https://github.com/Lichess4545/heltour/commit/4a486fa4956e1ddb6318be1b64672381e242269a))
- Always reset the db on start. ([80ae906](https://github.com/Lichess4545/heltour/commit/80ae9063464445cc8c348cb82856811e9e6b2a03))
- Reset usernames as well (just in case) ([d176521](https://github.com/Lichess4545/heltour/commit/d176521343d9aba755627664c39eea9b69f59727))
- Merging migrations ([51e0a74](https://github.com/Lichess4545/heltour/commit/51e0a7421eb88968b914abbdd43cf03ec049bed0))
- Remove android app ([b668631](https://github.com/Lichess4545/heltour/commit/b668631b8988229108ed5749b0ba592d755f1fa7))
- Fix invite of chesster ([0d0321a](https://github.com/Lichess4545/heltour/commit/0d0321af1f7fb8707e9787d57f039d2546c79d7f))
- Always set pending on creation ([1e850f7](https://github.com/Lichess4545/heltour/commit/1e850f735e8aa57decbea82351161177c54a4123))
- logs ([a6e725b](https://github.com/Lichess4545/heltour/commit/a6e725b7343da9f7f7ede52265c2aabdf4526233))
- Protecsnek ([a2edb79](https://github.com/Lichess4545/heltour/commit/a2edb7942071581b28114c765980ae62d22f5d70))
- protecsnek ([91d1bf3](https://github.com/Lichess4545/heltour/commit/91d1bf35eb95fec93e4c4984689b9868dcc92b9d))
- new rate limits ([3a375a8](https://github.com/Lichess4545/heltour/commit/3a375a8e180a02d9857c2dba0d587cc60dcbe524))
- minor refactor ([d72d7f4](https://github.com/Lichess4545/heltour/commit/d72d7f43bf227b7da2060aa0865ff876478b69d0))
- minor tweak for the latest season query as well ([f6869e1](https://github.com/Lichess4545/heltour/commit/f6869e10cdc0079eb53e51918a9b44a9fb924f5d))
- minor refactor ([853de36](https://github.com/Lichess4545/heltour/commit/853de366dab9b64864d2edf02d44e26d7fff93db))
- minor tweak for the latest season query as well ([a7abd64](https://github.com/Lichess4545/heltour/commit/a7abd646d55ee721c8caedca50f6df83851a2b6f))
- merging migrations ([570b9b2](https://github.com/Lichess4545/heltour/commit/570b9b24dee8d1af753eb3f681b8682dc58c2aa9))
- Hide this for now ([48ff5d2](https://github.com/Lichess4545/heltour/commit/48ff5d2397e24ce33ec7707b9beebb106c058d65))
- indentation ([43f92e5](https://github.com/Lichess4545/heltour/commit/43f92e528b487c69cec6aef6d6404f7a82a93c92))
- Add more-itertools ([bfb05a6](https://github.com/Lichess4545/heltour/commit/bfb05a6326987baf95f2c39232c00eb189e3affd))
- Don't send registration received emails. ([2c65f65](https://github.com/Lichess4545/heltour/commit/2c65f65bc82189c255e0adf9203bd20bd04a0559))
- update start.sh to make it more modern and resilient, straight to master ([7659c4a](https://github.com/Lichess4545/heltour/commit/7659c4a0499071a279972bf0ff00eb73682a3798))
- start the devenv takeover ([ffe0c58](https://github.com/Lichess4545/heltour/commit/ffe0c5858249f02ae1db22355264fea13f3855a4))

### Other

- add calendar link to intro message ([39eca91](https://github.com/Lichess4545/heltour/commit/39eca914e475240a0f00e478e22a03e602c2facd))
- use api for sending mail ([e526b25](https://github.com/Lichess4545/heltour/commit/e526b257ede03f766bb42def33472b0781b5dc27))
- fix small formatting problem ([f39d150](https://github.com/Lichess4545/heltour/commit/f39d15052e5bfa634846f19ed7a1a69110f433da))

