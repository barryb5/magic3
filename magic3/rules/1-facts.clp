; The kinds of fact on the whiteboard. Slots a fact doesn't use hold nil, or () for a list.
; Every name here matches a field the engine reads or writes in Python.

; --- The game picture and what the engine is doing. Rules may only read these. ---

(deftemplate turn (slot number) (slot active) (slot step) (slot priority))

(deftemplate player
   (slot id) (slot life) (slot poison) (slot hand) (slot library)
   (slot spells)                         ; cast this turn
   (multislot devotion)                  ; colour then number: G 3
   (multislot identity))                 ; the colours of this player's commander

(deftemplate permanent
   (slot id)
   (slot card)                           ; the key of the face that is up, such as gyre-sage
   (slot name) (slot controller) (slot owner) (slot timestamp) (slot tapped)
   (multislot supertypes) (multislot types) (multislot subtypes) (multislot colors)
   (multislot keywords)                  ; lower case, with hyphens: double-strike
   (multislot counters)                  ; name then number: +1/+1 2
   (slot power) (slot toughness) (slot mana-value)
   (slot commander) (slot level)
   (slot attacking)                      ; the player it attacks, or whose planeswalker or battle it attacks
   (slot attacked)                       ; that planeswalker or battle
   (slot blocked) (slot blocking)        ; whether it was blocked, once that is decided, or the attacker it blocks
   (slot attached-to) (slot attached-player)   ; the permanent or player this Aura or Equipment is on
   (slot chosen-color) (slot chosen-type)   ; as it entered
   (slot prepared)                       ; whether it may cast a copy of its second half
   (slot protector) (slot token)         ; the player who defends a battle, and whether it is a token
   (slot x) (slot paid) (slot cast-from) ; as chosen for the spell that became it. cast-from is nil if it wasn't cast
   (slot left))                          ; TRUE if it has just gone, shown as it last was

; A spell, or an ability, whose card is nil.
(deftemplate stack-item
   (slot id) (slot card) (slot controller) (multislot types) (multislot subtypes) (multislot supertypes) (multislot colors)
   (slot mana-value) (slot costs-x)      ; whether its mana cost has an X
   (slot spent)                          ; how much mana was spent to cast it
   (slot ability) (multislot keywords)   ; an ability's name, or a spell's keywords
   (slot targets) (multislot target-objects) (multislot target-players))   ; how many targets, and which

; A card in a graveyard or in exile.
(deftemplate zone-card
   (slot id) (slot zone) (slot card) (slot owner) (multislot types) (multislot subtypes) (multislot supertypes)
   (slot mana-value) (multislot counters) (slot suspended))

; A permanent that is phased out. It has no permanent fact, as it is treated as though it doesn't exist.
(deftemplate phased-out (slot id))

; A card about to enter the battlefield because of this to-do line.
(deftemplate entering
   (slot line) (slot object) (slot card) (multislot types) (slot controller)
   (slot x) (slot paid) (slot cast-from) ; as in permanent, if it is a spell resolving
   (slot round))                         ; goes up each time a replacement changes the line

; This player is about to be offered actions. Posted fresh each time, so rules that offer actions match again.
(deftemplate choosing (slot player))

(deftemplate happened
   (slot id) (slot action) (slot object) (slot was) (slot card) (slot player) (slot from) (slot to)
   (slot nth)                            ; which draw of the turn this was, for that player
   (slot source) (slot amount) (slot combat) (slot ability) (slot step) (slot reason)
   (slot by)                             ; for become-target and attack: who controls the source or attacker
   (slot attacker)                       ; for block
   (slot host)                           ; for attach and unattach, the permanent it is on. player is set instead for a player
   (slot defender) (slot attacked)       ; for attack, as in permanent. player is set only if a player is attacked
   (multislot mana) (multislot counters))

; The spell or ability resolving now. For a spell, ability is "spell".
(deftemplate resolving
   (slot ability) (slot source) (slot controller) (slot object) (slot card) (slot event) (slot about)
   (multislot modes) (slot x) (slot paid)   ; as chosen while casting
   (multislot paid-with)                 ; objects tapped, sacrificed and so on to pay for it
   (slot from) (slot promised)           ; the zone it was cast from, and who was promised a gift
   (slot nth)                            ; times this ability of this source has resolved this turn, with this one
   (slot color)                          ; from a choose-color line
   (slot asked)                          ; from an offer line, the player it was made to
   (slot timestamp))                     ; for any continuous effect it creates

; Posted beside resolving: its targets that are still legal, and what a choose line picked.
(deftemplate target (slot slot) (slot mode) (slot object) (slot player) (slot share))
(deftemplate chosen (slot object) (slot player))

; Posted beside resolving in every step after the first: each thing this effect has already done, such as draw-card, for
; "a player who drew a card this way".
(deftemplate did (slot id) (slot action) (slot object) (slot was) (slot from) (slot to) (slot player) (slot amount)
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
   (slot host) (slot host-player)        ; for attach, or an Aura entering: what it goes on
   (slot color) (slot chosen-type)       ; for a permanent entering, what was chosen; the engine fills these in
   (slot copy)                           ; for create-token, what to copy; for a permanent entering, the engine fills this in
   (slot ability) (slot otherwise)       ; the next step of this effect, and the one if an offer is refused
   (slot position)                       ; for a move to a library, how far from the top: 7 is seventh
   (slot shuffle)                        ; FALSE for a search that doesn't shuffle afterwards
   (slot rest)                           ; for dig, where the cards not taken go: graveyard, bottom, bottom-ordered or top.
                                         ; for search, where all but the first card found go
   (slot most) (slot from)               ; for dig, how many may be taken; for choose, hand to pick from there
   (multislot without)                   ; types that a card to find must not have
   (multislot pay-with)                  ; for an offer, names of object-cost facts, as in action
   (slot attacking)                      ; TRUE for create-token, if they enter attacking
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
   (multislot counters)                  ; a cost of removing these from it
   (slot waterbend)                      ; tapping artifacts and creatures helps pay
   (multislot pay-with)                  ; names of object-cost facts: things to sacrifice, discard and so on
   (slot free)                           ; TRUE if its mana cost isn't paid
   (slot permit)                         ; copied from a permit
   (slot from)                           ; for cast, the zone the card is in
   (slot gift) (slot to-hand) (slot loyalty)   ; promises a gift; costs returning it to hand; loyalty as in loyalty-ability
   (slot defender) (slot attacked)       ; for attack, as in permanent
   (slot attacker)                       ; for block, the attacker blocked
   (multislot adds)                      ; for mana: the choices, such as C or GU
   (multislot only) (multislot only-ability)   ; for mana that can be spent only on some spells, or some abilities: any or
                                         ; all, then types. Without the second, on no abilities
   (multislot types) (multislot subtypes) (multislot supertypes) (multislot colors) (slot mana-value))   ; of a spell to cast

(deftemplate proposal
   (slot line) (slot rule) (slot source)
   (multislot changes)                   ; field then value: tapped TRUE
   (multislot counters)                  ; more counters for it to enter with
   (slot unless-life) (multislot unless-reveal))   ; what the player may do to avoid it

(deftemplate trigger-pending
   (slot ability) (slot source) (slot controller) (slot event)
   (slot about)                          ; an object the ability needs to remember
   (slot mana))                          ; TRUE for a triggered mana ability, which doesn't use the stack

(deftemplate may-pick (slot for) (slot slot (default 1)) (slot object) (slot player))

; This player may cast this card from where it is, or with play TRUE, also play it as a land. The duration is turn,
; end-next-turn for the end of that player's next turn, or choice for this one time.
; pay-with is an extra cost, as in action. permit names the source of the permission, and a cast event repeats it.
(deftemplate permit
   (slot player) (slot object) (slot duration) (slot exile) (multislot pay-with) (slot permit) (slot play))

; what is lands, for extra land plays; hand-size, for no maximum; flash, to cast spells as though they had flash; or
; free-spells, to cast spells from hand without paying their mana costs; or flash-types, to cast these types as flash does
(deftemplate allowance (slot player) (slot what) (slot amount) (slot source) (multislot types))
; For every spell this player casts, or only for this object and this side of it, or for this ability of it.
(deftemplate cost-change (slot player) (slot object) (slot card) (slot ability) (slot amount) (slot source))

(deftemplate effect
   (slot source) (slot timestamp)
   (slot duration)                       ; source, turn, next-turn for the player named, or always
   (slot player)
   (multislot affects)                   ; object IDs, or a description: types Creature controller you. attached source is
                                         ; whatever the source is attached to
   (multislot operations)                ; layer 6 add-keywords flying layer 7c power 1 toughness 1
   (slot each))                          ; for "+1/+1 for each Elf", the Elf. CLIPS merges facts that are the same, and this
                                         ; keeps one effect for each apart

; Prevents damage to a player, to an object, or from a source. Those left out match anything. With combat TRUE, only
; combat damage. With an amount, only that much in all.
(deftemplate prevention
   (slot to-player) (slot to-object) (slot from) (slot combat) (slot amount) (slot duration) (slot player) (slot source))

; This attack or block would meet a requirement. object is the creature it is on. Two facts with the same requirement,
; object and source are one requirement that either option meets.
(deftemplate obeys (slot option) (slot object) (slot requirement) (slot source))

; If this attacker is blocked, by at least and at most this many creatures
(deftemplate limit (slot attacker) (slot least (default 1)) (slot most))

; What a player must pay for this attack. Several for one attack are added up.
(deftemplate attack-cost (slot option) (slot source) (multislot cost))

(deftemplate note (slot name) (slot source) (multislot data) (slot duration) (slot player))

; --- Facts that card files state about a card, for the shared rules to use. ---

(deftemplate taps-for (slot card) (multislot mana) (slot ability) (multislot cost))
(deftemplate enters-tapped (slot card))
(deftemplate enters-prepared (slot card))
(deftemplate enters-tapped-unless (slot card) (slot life) (multislot reveal))
; Mana of a land whose abilities are written as rules, for lands that copy what others could produce. With chosen, it is the
; colour chosen as it entered.
(deftemplate could-produce (slot card) (multislot mana) (slot chosen))
(deftemplate copies-mana (slot card) (slot whose) (slot colorless))   ; whose is yours or opponents
(deftemplate grants (slot card) (slot what) (slot amount (default 1)))

; --- Facts that card files state about a card, for the engine to use. ---
; A spell is known by its card, with ability spell. An ability is known by its own name, with no card.

(deftemplate needs-target
   (slot card) (slot ability (default spell)) (slot mode) (slot slot (default 1))
   (slot min (default 1)) (slot max (default 1))   ; a number or X
   (slot each-opponent)                  ; TRUE for this many from each opponent
   (slot divide)                         ; a number to divide among the targets
   (slot without))                       ; no targets if this cast-option was used
(deftemplate modes (slot card) (slot ability (default spell)) (slot min) (slot max) (multislot extra-cost))
(deftemplate mode (slot card) (slot ability (default spell)) (slot number) (slot text) (multislot cost))
(deftemplate cast-option (slot card) (slot name) (multislot cost) (slot instead) (multislot pay-with) (slot gift)
   (slot least) (slot most))             ; modes to choose if it is used
(deftemplate cast-cost (slot card) (multislot cost) (multislot pay-with))   ; an additional cost that must be paid
(deftemplate hand-ability (slot card) (slot does) (multislot cost) (multislot pay-with))
(deftemplate loyalty-ability (slot card) (slot does) (slot loyalty))   ; loyalty is the cost: 1, -2 or -X
(deftemplate foretell (slot card) (multislot cost))

; A cost of objects to sacrifice, discard, exile, tap or return (to hand): count of them, which may be X. Rules answer a
; picking with this ability to say which can pay it. But rules can't see hands, so with (from hand) the engine offers
; the cards there that match the types, subtypes and colors given, if any.
(deftemplate object-cost
   (slot ability) (slot does) (slot count (default 1)) (slot from)
   (slot total)                          ; the total power they must have, instead of a count, as for crew
   (multislot types) (multislot subtypes) (multislot colors))

; What an Aura can enchant: a permanent with any of these types, or any permanent if none are given, or a player.
; controller is you or opponent. The engine reads this to know that the spell needs a target. A card with a narrower rule
; can also take away the may-picks that don't fit.
(deftemplate enchant (slot card) (multislot types) (slot controller) (slot player))

; "As this enters, choose a color." It is then the permanent's chosen-color.
; With what as type, it is a creature type, and then its chosen-type. without is a colour that can't be chosen.
(deftemplate enters-choosing (slot card) (slot what) (slot without))

; "You may have this enter as a copy of ...". Rules say what, as may-picks for the ability that picks names. The rest is "except it's ...",
; as for a create-token line.
(deftemplate enters-as-copy
   (slot card) (slot picks) (multislot types) (multislot subtypes) (multislot keywords) (multislot without)
   (slot power) (slot toughness))

; Another cost to cast a card for from the graveyard, after which it is exiled. name is what a permanent or spell is paid with.
(deftemplate graveyard-cast (slot card) (slot name) (multislot cost) (multislot pay-with))

; --- And some for the shared rules ---

(deftemplate equip (slot card) (multislot cost))
(deftemplate attached-gets (slot card) (multislot operations))   ; as in effect, for what this is attached to
(deftemplate attached-cant (slot card) (slot what))   ; attack, block, untap (in its untap step), or activate abilities

(deftemplate cant-be-countered (slot card))
