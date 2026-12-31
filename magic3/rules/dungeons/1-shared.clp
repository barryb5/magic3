; Venturing into dungeons, and the initiative (rules 309 and 727). These files are loaded only for decks that use them.
; Each dungeon states its rooms, numbered as they are printed. The engine keeps track of where each player is.

; When you move your venture marker into this room, ... (rule 309.4c)
(defrule room-ability
   (happened (id ?event) (action enter-room) (object ?dungeon) (card ?card) (player ?c) (nth ?n))
   (room (card ?card) (number ?n) (does ?ability))
   =>
   (assert (trigger-pending (ability ?ability) (source ?dungeon) (controller ?c) (event ?event))))

; Rooms with a target creature
(deftemplate targets-creature (slot room))

(defrule room-targets-creature
   (picking (id ?id) (ability ?ability))
   (targets-creature (room ?ability))
   (permanent (id ?p) (types $? Creature $?) (left FALSE))
   =>
   (assert (may-pick (for ?id) (object ?p))))

; --- The initiative. Its abilities have no source, and belong to whoever had it as they triggered (rule 727.2). ---

; At the beginning of the upkeep of the player who has the initiative, that player ventures into Undercity.
(defrule initiative-upkeep
   (happened (id ?event) (action begin-step) (step upkeep) (player ?c))
   (player (id ?c) (initiative TRUE))
   =>
   (assert (trigger-pending (ability initiative) (controller ?c) (event ?event))))

; Whenever a player takes the initiative, that player ventures into Undercity.
(defrule initiative-taken
   (happened (id ?event) (action take-initiative) (player ?c))
   =>
   (assert (trigger-pending (ability initiative) (controller ?c) (event ?event))))

(defrule initiative-resolve
   (resolving (ability initiative) (controller ?c))
   =>
   (assert (todo (action venture) (player ?c) (to undercity))))

; Whenever one or more creatures a player controls deal combat damage to the player who has the initiative, the controller of
; those creatures takes the initiative. Without its event, several creatures of one player trigger this once.
(defrule initiative-stolen
   (happened (action damage) (combat TRUE) (player ?c) (source ?attacker))
   (player (id ?c) (initiative TRUE))
   (permanent (id ?attacker) (controller ?by) (types $? Creature $?))
   =>
   (assert (trigger-pending (ability initiative-stolen) (controller ?c) (about ?by))))

(defrule initiative-stolen-resolve
   (resolving (ability initiative-stolen) (about ?by))
   =>
   (assert (todo (action take-initiative) (player ?by))))
