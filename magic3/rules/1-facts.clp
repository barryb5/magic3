; The kinds of fact on the whiteboard. Slots a fact doesn't use hold nil, or () for a list.
; Every name here matches a field the engine reads or writes in Python.

; --- The game picture and what the engine is doing. Rules may only read these. ---

; time is day or night, or nil if it is neither yet. nth is 2 in the second upkeep step of the turn, for example.
(deftemplate turn (slot number) (slot active) (slot step) (slot priority) (slot time) (slot nth))

(deftemplate player
   (slot id) (slot life) (slot poison) (slot experience) (slot rad) (slot hand) (slot library)
   (slot speed) (slot initiative)        ; 0 for no speed; TRUE if they have the initiative
   (slot monarch)                        ; TRUE if they are the monarch
   (multislot completed)                 ; the dungeons they have completed, such as undercity
   (slot spells)                         ; cast this turn
   (multislot devotion)                  ; colour then number: G 3. Also for two colours together, in the order WUBRG: B/R 4
   (multislot identity))                 ; the colours of this player's commander

(deftemplate permanent
   (slot id)
   (slot card)                           ; the key of the face that is up, such as gyre-sage, or nil if it has lost its abilities
   (slot prints)                         ; that key even so, for rules that post an effect with printed TRUE
   (slot name) (slot controller) (slot owner) (slot timestamp) (slot tapped)
   (multislot supertypes) (multislot types) (multislot subtypes) (multislot colors)
   (multislot keywords)                  ; lower case, with hyphens: double-strike. One such as has-tester-1 stands for an ability in
                                         ; quotation marks, whose rules look for it here instead of looking for a card
   (multislot counters)                  ; name then number: +1/+1 2
   (slot power) (slot toughness) (slot mana-value)
   (slot commander) (slot level)
   (slot face-down)                      ; TRUE for one that is face down. Rules then see a 2/2 creature with no name, whose card is face-down
   (slot attacking)                      ; the player it attacks, or whose planeswalker or battle it attacks
   (slot attacked)                       ; that planeswalker or battle
   (slot blocked) (slot blocking)        ; whether it was blocked, once that is decided, or the attacker it blocks
   (multislot blocks)                    ; every attacker it blocks, for one that can block several
   (slot attached-to) (slot attached-player)   ; the permanent or player this Aura or Equipment is on
   (slot chosen-color) (slot chosen-type) (slot chosen-value)   ; as it entered. The value is a number, or odd or even
   (multislot doors)                     ; for a Room, the card names of its unlocked halves, which its rules match instead of card
   (slot prepared)                       ; whether it may cast a copy of its second half
   (slot sector)                         ; alpha, beta or gamma, while something has space sculptor
   (slot protector) (slot token)         ; the player who defends a battle, and whether it is a token
   (slot x) (slot paid) (slot cast-from) ; as chosen for the spell that became it. cast-from is nil if it wasn't cast
   (slot spent)                          ; how much mana was spent to cast it
   (slot left))                          ; TRUE if it has just gone, shown as it last was

; A spell, or an ability, whose card is nil.
(deftemplate stack-item
   (slot id) (slot card) (slot controller) (multislot types) (multislot subtypes) (multislot supertypes) (multislot colors)
   (slot mana-value) (slot costs-x)      ; whether its mana cost has an X
   (slot spent)                          ; how much mana was spent to cast it
   (slot face-down)                      ; as in permanent
   (slot power) (slot toughness)         ; as printed
   (slot ability) (multislot keywords)   ; an ability's name, or a spell's keywords
   (slot targets) (multislot target-objects) (multislot target-players))   ; how many targets, and which

; A card in a graveyard or in exile. Of one that is face down, only the id, zone and owner are known (rule 406.3a).
(deftemplate zone-card
   (slot id) (slot zone) (slot card) (slot name) (slot owner) (multislot types) (multislot subtypes) (multislot supertypes)
   (slot mana-value) (multislot counters) (slot suspended)
   (slot discarded))                     ; TRUE if it is in a graveyard because it was discarded this turn

; A permanent that is phased out. It has no permanent fact, as it is treated as though it doesn't exist.
(deftemplate phased-out (slot id))

; A card or token about to be put into a graveyard by this to-do line, from anywhere.
(deftemplate burying (slot line) (slot object) (slot owner) (slot token))

; A card about to enter the battlefield because of this to-do line.
(deftemplate entering
   (slot line) (slot object) (slot card) (multislot types) (multislot subtypes) (slot controller) (slot token) (slot mana-value)
   (slot x) (slot paid) (slot cast-from) (slot spent)   ; as in permanent, if it is a spell resolving
   (slot round))                         ; goes up each time a replacement changes the line

; This player is about to be offered actions. Posted fresh each time, so rules that offer actions match again.
(deftemplate choosing (slot player))

(deftemplate happened
   (slot id) (slot action) (slot object) (slot was) (slot card) (slot player) (slot from) (slot to)
   (slot nth)                            ; which draw of the turn this was, for that player. For chapter, its number.
                                         ; For begin-step, which step of its kind this is this turn
   (slot source) (slot amount) (slot combat) (slot ability) (slot step) (slot reason)
                                         ; for become-day and become-night, from is what it was, if either
   (slot shares)                         ; for spend-mana, whether the spell shares a creature type with the player's commander
   (slot by)                             ; for become-target, attack and damage: who controls the source or attacker. For add-counters,
                                         ; who put them there
   (multislot types)                     ; for a card that went to a graveyard, or left one, a hand or a library: what is printed on it
   (slot attacker)                       ; for block
   (slot excess)                         ; for damage to a permanent, how much of it was more than lethal
   (slot host)                           ; for attach and unattach, the permanent it is on. player is set instead for a player
   (slot tag)                            ; for begin-step, which phase that an effect added this is. For become, monstrous or renowned.
                                         ; For activate, loyalty if it was a loyalty ability
   (slot defender) (slot attacked)       ; for attack, as in permanent. player is set only if a player is attacked
   (multislot mana) (multislot counters))

; The spell or ability resolving now. For a spell, ability is "spell".
(deftemplate resolving
   (slot ability) (slot source) (slot controller) (slot object) (slot card) (slot event) (slot about) (slot much)
   (multislot modes) (slot x) (slot paid)   ; as chosen while casting
   (multislot paid-with)                 ; objects tapped, sacrificed and so on to pay for it
   (slot from) (slot promised)           ; the zone it was cast from, and who was promised a gift
   (slot nth)                            ; times this ability of this source has resolved this turn, with this one
   (slot color) (slot sector)            ; from a choose-color or choose-sector line
   (slot chosen-type)                    ; from a choose-type line
   (slot asked)                          ; from an offer line, the player it was made to
   (slot timestamp))                     ; for any continuous effect it creates

; Posted beside resolving: its targets that are still legal, and what a choose line picked.
(deftemplate target (slot slot) (slot mode) (slot object) (slot player) (slot share))
(deftemplate chosen (slot object) (slot player))

; Posted beside resolving in every step after the first: each thing this effect has already done, such as draw-card, for
; "a player who drew a card this way".
(deftemplate did (slot id) (slot action) (slot object) (slot was) (slot from) (slot to) (slot player) (slot amount)
   (slot excess (default 0))             ; for damage to a permanent, how much of it was more than lethal
   (multislot counters))

; Someone is about to pick targets, or make another choice. Rules answer with a may-pick for each legal choice.
(deftemplate picking
   (slot id) (slot ability) (slot card) (slot controller) (slot source) (slot mode) (slot x) (slot about)
   (slot event) (multislot colors)
   (slot targeted))                      ; TRUE for targets, so that hexproof applies

; --- What rules may add, change and remove. ---

(deftemplate todo
   (slot id (default-dynamic (gensym*)))
   (slot action) (slot object) (slot player) (slot source) (slot to) (slot controller) (slot face)
   (slot bottom) (slot tapped) (slot count) (slot amount) (slot combat) (slot reason)
   (multislot mana) (multislot counters) (multislot objects)
   (slot suspend) (slot step)
   (slot tag)                            ; for extra-phase, a name for it, so that a delayed trigger can wait for that one
   (slot after)                          ; phase for an extra-step that comes after this phase, not after this step
   (slot host) (slot host-player)        ; for attach, or an Aura entering or created: what it goes on
   (slot color) (slot chosen-type) (slot chosen-value)   ; for a permanent entering, what was chosen; the engine fills these in
                                         ; For change-text, either is the kinds of word (color, land, creature) and without what the new one can't be
   (slot copy)                           ; for create-token and become-copy, what to copy; for a permanent entering, the engine fills this in
   (slot ability) (slot otherwise)       ; the next step of this effect, and the one if an offer is refused
   (slot position)                       ; for a move to a library, how far from the top: 7 is seventh
   (slot shuffle)                        ; FALSE for a search that doesn't shuffle afterwards
   (slot rest)                           ; for dig, where the cards not taken go: graveyard, bottom, bottom-ordered or top.
                                         ; for search, where all but the first card found go, or with only, those of other types
                                         ; for dig-until, exile if they stay there; for reveal-until, top if they do
   (slot drawn)                          ; TRUE for a choose from hand of only what was drawn this turn
   (slot play)                           ; TRUE for a cast that may also play a land
   (slot pays)                           ; TRUE for a cast that isn't free. otherwise is then the step that follows if nothing is cast
   (slot face-down)                      ; TRUE for a move to exile that only the owner sees. For a move to the battlefield or the stack,
                                         ; and for manifest, why it is face down: morph, disguise, manifest, cloak or effect
   (slot yes) (slot no)                  ; for an offer that is a choice of two things, what they are called
   (slot whose)                          ; for search and dig, the player whose library it is, if not that of the one looking
   (slot reveals)                        ; for search and dig, taken if everyone sees the cards taken. For dig, all if they see every card
   (slot unlike)                         ; for dig-until, a spell or card whose name the card found can't have
   (slot exact)                          ; for search, the mana value that a card must have
   (slot unalike)                        ; for search, how many cards with different names must be found. Then only one of them,
                                         ; picked at random, goes anywhere, and otherwise none do
   (slot only)                           ; for search, the type of the cards that go to the first place
   (slot regenerate)                     ; FALSE for a destroy that regeneration can't stop
   (slot rider)                          ; for add-mana, the ability that triggers as this mana is spent on a spell
   (slot most) (slot from)               ; for dig, how many may be taken; for choose, hand or command (for a commander) to pick from there; for search, either
                                         ; if it is of the library, the graveyard or both
   (slot one-each)                       ; TRUE for a dig that takes at most one card for each of its types
   (multislot either)                    ; kinds of card to find, as words that must all fit: R Creature or Artifact Creature
   (multislot without)                   ; types that a card to find must not have, or that a copy lacks. A copy may lack its mana-cost
   (multislot set)                       ; for a copy, which of colors, types and subtypes replace its own instead of adding to them
   (multislot keeps)                     ; for become-copy, colors if it keeps its own
   (slot halved)                         ; for create-token, up or down: a copy with half the power and toughness, rounded this way
   (slot duration)                       ; for become-copy: turn, next-turn, or none for good. For add-mana, combat if it lasts
                                         ; until end of combat
   (multislot pay-with)                  ; for an offer, names of object-cost facts, as in action
   (slot attacking)                      ; TRUE for create-token and reveal-until, if what enters is attacking
   (slot least) (multislot cost) (slot waterbend) (slot exile) (slot haste)
   (slot name) (multislot types) (multislot subtypes) (multislot supertypes) (multislot colors)
   (multislot keywords) (slot power) (slot toughness)
   (multislot considered))               ; replacements already applied; the engine fills this in

(deftemplate action
   (slot id)                             ; for attack and block, a number that obeys facts refer to
   (slot action) (slot player) (slot object) (slot card) (slot face) (slot ability)
   (multislot cost) (slot tap) (slot sacrifice) (slot discard)
   (slot speed)                          ; sorcery, if it can only be used when a sorcery could be cast
   (slot paid)                           ; the cast-option this uses, such as overload
   (slot least) (slot most)              ; modes that must and may be chosen, if not the usual number
   (slot exile)                          ; for cast, exile the spell instead of putting it anywhere; or a cost of exiling it
   (multislot counters)                  ; a cost of removing these from it, or of putting them on it if the number is below 0
   (slot rider)                          ; for mana, as in todo
   (slot exert)                          ; a cost of exerting it
   (slot waterbend)                      ; tapping artifacts and creatures helps pay
   (multislot pay-with)                  ; names of object-cost facts: things to sacrifice, discard and so on
   (slot face-down)                      ; for cast, as in todo. The spell's card is then face-down
   (slot free)                           ; TRUE if its mana cost isn't paid
   (slot permit)                         ; copied from a permit
   (multislot gains)                     ; for cast, keywords that help pay for it and that it doesn't have itself: convoke
   (slot from)                           ; for cast, the zone the card is in
   (slot gift) (slot to-hand) (slot loyalty)   ; promises a gift; costs returning it to hand; loyalty as in loyalty-ability
   (slot defender) (slot attacked)       ; for attack, as in permanent
   (slot attacker)                       ; for block, the attacker blocked
   (multislot adds)                      ; for mana: the choices, such as C or GU
   (slot mix)                            ; for mana that is this much in any combination of the choices
   (multislot only) (multislot only-ability)   ; for mana that can be spent only on some spells, or some abilities: any or
                                         ; all, then types. Without the second, on no abilities
   (multislot types) (multislot subtypes) (multislot supertypes) (multislot colors) (slot mana-value))   ; of a spell to cast

(deftemplate proposal
   (slot line) (slot rule) (slot source)
   (multislot changes)                   ; field then value: tapped TRUE
   (multislot counters)                  ; more counters for it to enter with
   (slot riot)                           ; TRUE for the player's choice of a +1/+1 counter or haste, or unleash for one or none
   (slot unless-life) (multislot unless-reveal))   ; what the player may do to avoid it

(deftemplate trigger-pending
   (slot ability) (slot source) (slot controller) (slot event)
   (slot about)                          ; an object the ability needs to remember
   (slot much)                           ; an amount it needs to remember as well
   (slot which)                          ; anything that tells it from another instance of the same ability on the same source
   (slot single)                         ; TRUE if nothing makes it trigger an additional time: it is delayed or reflexive, or
                                         ; triggers only once each turn
   (multislot again)                     ; what makes it trigger an additional time, once for each
   (slot mana))                          ; TRUE for a triggered mana ability, which doesn't use the stack

(deftemplate may-pick (slot for) (slot slot (default 1)) (slot object) (slot player))

; This player may cast this card from where it is, or with play TRUE, also play it as a land. The duration is turn,
; end-next-turn for the end of that player's next turn, or choice for this one time.
; pay-with is an extra cost, as in action. permit names the source of the permission, and a cast event repeats it.
; With paid, a card in a graveyard has flashback or mayhem, whichever this is, for its mana cost.
(deftemplate permit
   (slot player) (slot object) (slot duration) (slot exile) (multislot pay-with) (slot permit) (slot play) (slot paid))

; what is lands, for extra land plays; hand-size, for no maximum; flash, to cast spells as though they had flash; or
; free-spells, to cast spells from hand without paying their mana costs; or flash-types, to cast these types as flash does
(deftemplate allowance (slot player) (slot what) (slot amount) (slot source) (multislot types))
; For every spell this player casts, or only for this object and this side of it, or for this ability of it.
; With bestow TRUE or FALSE, only if it is, or isn't, cast that way, which changes what types it has.
(deftemplate cost-change (slot player) (slot object) (slot card) (slot ability) (slot amount) (slot source) (slot bestow))

(deftemplate effect
   (slot source) (slot timestamp)
   (slot duration)                       ; source, turn, next-turn for the player named, or always
   (slot player)
   (slot printed)                        ; TRUE if it comes from an ability of its source. The rule then finds the source by its
                                         ; prints slot, and the layers decide whether losing that ability ends this (rule 613.6)
   (multislot affects)                   ; object IDs, or a description: types Creature controller you. attached source is
                                         ; whatever the source is attached to. not-supertypes Basic is what isn't basic
   (multislot operations)                ; layer 6 add-keywords flying layer 7c power 1 toughness 1
   (slot each)                           ; for "+1/+1 for each Elf", the Elf. CLIPS merges facts that are the same, and this
                                         ; keeps one effect for each apart
   (slot which))                         ; as in trigger-pending, for an ability that something was given twice

; Prevents damage to a player, to an object, or from a source. Those left out match anything. With combat TRUE, only
; combat damage. With an amount, only that much in all.
(deftemplate prevention
   (slot to-player) (slot to-object) (slot from) (slot combat) (slot amount) (slot duration) (slot player) (slot source))

; This attack or block would meet a requirement. object is the creature it is on. Two facts with the same requirement,
; object and source are one requirement that either option meets.
(deftemplate obeys (slot option) (slot object) (slot requirement) (slot source))

; If this attacker is blocked, by at least and at most this many creatures
(deftemplate limit (slot attacker) (slot least (default 1)) (slot most))

; At most this many creatures take one of the options in this group, which are attacks or blocks. The group is one ability's.
(deftemplate group-limit (slot option) (slot group) (slot most))

; What a player must pay for this attack or block. Several for one are added up.
(deftemplate combat-cost (slot option) (slot source) (multislot cost))

; Whoever taps this permanent for mana gets more: one of these in addition, such as G or GG, or with same TRUE, one mana of a type
; that it made. It is stated beforehand, while a player is choosing, so that what they can pay is known. The engine adds the mana
; as part of the mana ability, as triggered mana abilities don't use the stack (rule 605.4a).
(deftemplate mana-bonus (slot object) (slot source) (multislot adds) (slot same))

; This attacker may be exerted as it attacks.
(deftemplate may-exert (slot object))

; With a timestamp, two notes that are otherwise the same stay apart.
(deftemplate note (slot name) (slot source) (multislot data) (slot duration) (slot player) (slot timestamp))

; --- Facts that card files state about a card, for the shared rules to use. ---

(deftemplate taps-for (slot card) (multislot mana) (slot ability) (multislot cost))
(deftemplate enters-tapped (slot card))
; One chapter of a Saga, and the ability it triggers. One for each number, though chapters may share an ability.
(deftemplate chapter (slot card) (slot number) (slot does))
(deftemplate read-ahead (slot card))
; "This can't have more than seven dream counters on it."
(deftemplate counter-limit (slot card) (slot kind) (slot most))
; A dungeon card, and each of its rooms: the rooms its arrows lead to, and the ability that entering it triggers. One with a
; quality can only be entered by an effect that names it. Their rules are loaded only for decks that venture into dungeons.
(deftemplate dungeon (slot name) (slot key) (slot quality))
(deftemplate room (slot card) (slot number) (slot name) (multislot leads) (slot does))
(deftemplate enters-prepared (slot card))
(deftemplate unleashes (slot card))
(deftemplate enters-tapped-unless (slot card) (slot life) (multislot reveal))
; Mana of a land whose abilities are written as rules, for lands that copy what others could produce. With chosen, it is the
; colour chosen as it entered. With identity, any colour of its controller's commander.
(deftemplate could-produce (slot card) (multislot mana) (slot chosen) (slot identity))
(deftemplate copies-mana (slot card) (slot whose) (slot colorless))   ; whose is yours or opponents
(deftemplate grants (slot card) (slot what) (slot amount (default 1)))

; --- Facts that card files state about a card, for the engine to use. ---
; A spell is known by its card, with ability spell. An ability is known by its own name, with no card.

(deftemplate needs-target
   (slot card) (slot ability (default spell)) (slot mode) (slot slot (default 1))
   (slot min (default 1)) (slot max (default 1))   ; a number or X
   (slot each-opponent)                  ; TRUE for this many from each opponent, or as many as they have
   (slot divide)                         ; a number, or X, to divide among the targets
   (multislot other-than)                ; slots whose targets these must differ from, as "another target" must
   (slot without) (slot with))           ; no targets if this cast-option was used, or unless it was
(deftemplate modes (slot card) (slot ability (default spell)) (slot min) (slot max) (multislot extra-cost))
(deftemplate mode (slot card) (slot ability (default spell)) (slot number) (slot text) (multislot cost))
(deftemplate cast-option (slot card) (slot name) (multislot cost) (slot instead) (multislot pay-with) (slot gift)
   (slot least) (slot most))             ; modes to choose if it is used
; What it costs more for each target after the first
(deftemplate strive (slot card) (multislot cost))
(deftemplate cast-cost (slot card) (multislot cost) (multislot pay-with))   ; an additional cost that must be paid
(deftemplate hand-ability (slot card) (slot does) (multislot cost) (multislot pay-with))
; "Exile this card from your hand: Add {R}", with the choices as in action's adds
(deftemplate hand-mana (slot card) (multislot adds))
(deftemplate loyalty-ability (slot card) (slot does) (slot loyalty))   ; loyalty is the cost: 1, -2 or -X
; What turns it face up: the name is morph, megamorph or disguise, which also let it be cast face down. And the counters that it
; gets as it is turned face up, as kind then number.
(deftemplate turn-up (slot card) (slot name) (multislot cost) (multislot pay-with))
(deftemplate turns-up-with (slot card) (multislot counters))
(deftemplate foretell (slot card) (multislot cost))

; A cost of objects to sacrifice, discard, exile, tap or return (to hand): count of them, which may be X. Rules answer a
; picking with this ability to say which can pay it. But rules can't see hands, so with (from hand) the engine offers
; the cards there that match the types, subtypes and colors given, if any.
(deftemplate object-cost
   (slot ability) (slot does) (slot count (default 1)) (slot from)
   (slot total)                          ; the total power they must have, instead of a count, as for crew
   (slot of)                             ; or mana-value, if it is the total of that
   (slot random)                         ; TRUE if they are picked at random
   (multislot types) (multislot subtypes) (multislot colors))

; What an Aura can enchant: a permanent with any of these types or subtypes, or any permanent if none are given, or a player.
; controller is you or opponent. The engine reads this to know that the spell needs a target. A card with a narrower rule
; can also take away the may-picks that don't fit.
(deftemplate enchant (slot card) (multislot types) (multislot subtypes) (slot controller) (slot player))

; "As this enters, choose a color." It is then the permanent's chosen-color.
; With what as type, it is a creature type, and then its chosen-type. without is a colour that can't be chosen.
; With value, it is one of the options, and then its chosen-value.
(deftemplate enters-choosing (slot card) (slot what) (slot without) (multislot options))

; "You may have this enter as a copy of ...". Rules say what, as may-picks for the ability that picks names. The rest is "except it's ...",
; as for a create-token line.
(deftemplate enters-as-copy
   (slot card) (slot picks) (multislot types) (multislot subtypes) (multislot supertypes) (multislot colors) (multislot keywords)
   (multislot without) (multislot set) (multislot keeps) (slot name) (slot power) (slot toughness)
   (slot duration)                       ; turn if it is a copy only until end of turn
   (multislot enters-with))              ; counters, in threes: the type it must have, or any, then their kind and number, or X

; A cast-option called flash is for "You may cast this as though it had flash. If you cast it any time a sorcery couldn't have been
; cast, the controller of the permanent it becomes sacrifices it at the beginning of the next cleanup step." It is offered only then.

; Another cost to cast a card for from the graveyard. name is what a permanent or spell is paid with. It is exiled afterwards,
; except with mayhem, which needs it to have been discarded this turn.
(deftemplate graveyard-cast (slot card) (slot name) (multislot cost) (multislot pay-with))

; --- And some for the shared rules ---

(deftemplate equip (slot card) (multislot cost))
(deftemplate reconfigure (slot card) (multislot cost))   ; the engine reads this too, to let it be attached though a creature
(deftemplate attached-gets (slot card) (multislot operations))   ; as in effect, for what this is attached to
(deftemplate attached-cant (slot card) (slot what))   ; attack, block, untap (in its untap step), or activate abilities

(deftemplate cant-be-countered (slot card))

; A keyword that a card has several times, as in "Cascade, cascade". Only cascade says so, as each instance triggers.
(deftemplate has-times (slot card) (slot keyword) (slot times))

; What a ward costs, if that isn't just mana, which its keyword gives as in ward-2. This keyword is the card's own, such as
; ward-vein-ripper-1. The costs are as in a todo, and life is power to pay life equal to the power of what has the ward.
; With a choice of two costs, or-else is the keyword of the other, which another ward fact describes.
(deftemplate ward
   (slot keyword) (multislot cost) (multislot pay-with) (slot waterbend) (slot life) (slot or-else) (slot reason))
