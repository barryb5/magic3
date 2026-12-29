; The kinds of fact on the whiteboard. Slots a fact doesn't use hold nil, or () for a list.
; Every name here matches a field the engine reads or writes in Python.

; --- The game picture and what the engine is doing. Rules may only read these. ---

(deftemplate turn (slot number) (slot active) (slot step) (slot priority))

(deftemplate player
   (slot id) (slot life) (slot poison) (slot hand) (slot library)
   (slot spells)                         ; cast this turn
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
   (slot chosen-color)                   ; as it entered
   (slot protector) (slot token)         ; the player who defends a battle, and whether it is a token
   (slot x) (slot paid) (slot cast-from) ; as chosen for the spell that became it. cast-from is nil if it wasn't cast
   (slot left))                          ; TRUE if it has just gone, shown as it last was

; A spell, or an ability, whose card is nil.
(deftemplate stack-item
   (slot id) (slot card) (slot controller) (multislot types) (multislot colors) (slot mana-value)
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
   (slot line) (slot object) (slot card) (slot controller)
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
   (slot timestamp))                     ; for any continuous effect it creates

; Posted beside resolving: its targets that are still legal, and what a choose line picked.
(deftemplate target (slot slot) (slot mode) (slot object) (slot player) (slot share))
(deftemplate chosen (slot object) (slot player))

; Posted beside resolving in every step after the first: each thing this effect has already done, such as draw-card, for
; "a player who drew a card this way".
(deftemplate did (slot id) (slot action) (slot object) (slot player) (slot amount) (multislot counters))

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
   (slot color)                          ; for a permanent entering, the colour chosen; the engine fills this in
   (slot ability) (slot otherwise)       ; the next step of this effect, and the one if an offer is refused
   (slot position)                       ; for a move to a library, how far from the top: 7 is seventh
   (slot shuffle)                        ; FALSE for a search that doesn't shuffle afterwards
   (slot rest)                           ; for dig, where the cards not taken go: graveyard or bottom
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
   (slot most)                           ; modes that may be chosen, if not the usual number
   (slot exile)
   (multislot pay-with)                  ; names of object-cost facts: things to sacrifice, discard and so on
   (slot free)                           ; TRUE if its mana cost isn't paid
   (slot permit)                         ; copied from a permit
   (slot from)                           ; for cast, the zone the card is in
   (slot gift) (slot to-hand) (slot loyalty)   ; promises a gift; costs returning it to hand; loyalty as in loyalty-ability
   (slot defender) (slot attacked)       ; for attack, as in permanent
   (slot attacker)                       ; for block, the attacker blocked
   (multislot adds))                     ; for mana: the choices, such as C or GU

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

; This player may cast this card from where it is. The duration is turn, or choice for this one time.
; pay-with is an extra cost, as in action. permit names the source of the permission, and a cast event repeats it.
(deftemplate permit
   (slot player) (slot object) (slot duration) (slot exile) (multislot pay-with) (slot permit))

; what is lands, for extra land plays; hand-size, for no maximum; flash, to cast spells as though they had flash; or
; free-spells, to cast spells from hand without paying their mana costs
(deftemplate allowance (slot player) (slot what) (slot amount) (slot source))
(deftemplate cost-change (slot player) (slot amount) (slot source))

(deftemplate effect
   (slot source) (slot timestamp)
   (slot duration)                       ; source, turn, or next-turn for the player named
   (slot player)
   (multislot affects)                   ; object IDs, or a description: types Creature controller you. attached source is
                                         ; whatever the source is attached to
   (multislot operations))               ; layer 6 add-keywords flying layer 7c power 1 toughness 1

; Prevents damage to a player, to an object, or from a source. Those left out match anything. With combat TRUE, only
; combat damage. With an amount, only that much in all.
(deftemplate prevention
   (slot to-player) (slot to-object) (slot from) (slot combat) (slot amount) (slot duration) (slot player) (slot source))

; This attack or block would meet a requirement. object is the creature it is on. Two facts with the same requirement,
; object and source are one requirement that either option meets.
(deftemplate obeys (slot option) (slot object) (slot requirement) (slot source))

; If this attacker is blocked, by at least and at most this many creatures
(deftemplate limit (slot attacker) (slot least (default 1)) (slot most))

(deftemplate note (slot name) (slot source) (multislot data) (slot duration) (slot player))

; --- Facts that card files state about a card, for the shared rules to use. ---

(deftemplate taps-for (slot card) (multislot mana) (slot ability) (multislot cost))
(deftemplate enters-tapped (slot card))
(deftemplate enters-tapped-unless (slot card) (slot life) (multislot reveal))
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
(deftemplate cast-option (slot card) (slot name) (multislot cost) (slot instead) (multislot pay-with) (slot gift))
(deftemplate cast-cost (slot card) (multislot cost) (multislot pay-with))   ; an additional cost that must be paid
(deftemplate hand-ability (slot card) (slot does) (multislot cost) (multislot pay-with))
(deftemplate loyalty-ability (slot card) (slot does) (slot loyalty))   ; loyalty is the cost: 1, -2 or -X
(deftemplate foretell (slot card) (multislot cost))

; A cost of objects to sacrifice, discard, exile, tap or return (to hand): count of them, which may be X. Rules answer a
; picking with this ability to say which can pay it. But rules can't see hands, so with (from hand) the engine offers
; the cards there that match the types, subtypes and colors given, if any.
(deftemplate object-cost
   (slot ability) (slot does) (slot count (default 1)) (slot from) (multislot types) (multislot subtypes) (multislot colors))

; What an Aura can enchant: a permanent with any of these types, or any permanent if none are given, or a player.
; controller is you or opponent. The engine reads this to know that the spell needs a target. A card with a narrower rule
; can also take away the may-picks that don't fit.
(deftemplate enchant (slot card) (multislot types) (slot controller) (slot player))

; "As this enters, choose a color." It is then the permanent's chosen-color.
(deftemplate enters-choosing (slot card) (slot what))

; --- And some for the shared rules ---

(deftemplate equip (slot card) (multislot cost))
(deftemplate attached-gets (slot card) (multislot operations))   ; as in effect, for what this is attached to
(deftemplate attached-cant (slot card) (slot what))   ; attack, block, untap (in its untap step), or activate abilities

(deftemplate cant-be-countered (slot card))
