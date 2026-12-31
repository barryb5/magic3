; oracle a28f0f691f53
; Necromancy
; You may cast this spell as though it had flash. If you cast it any time a sorcery couldn't have been cast, the controller of the permanent it becomes sacrifices it at the beginning of the next cleanup step.
; When this enchantment enters, if it's on the battlefield, it becomes an Aura with "enchant creature put onto the battlefield with Necromancy." Put target creature card from a graveyard onto the battlefield under your control and attach this enchantment to it. When this enchantment leaves the battlefield, that creature's controller sacrifices it.

(deffacts necromancy
   (cast-option (card necromancy) (name flash))
   (needs-target (ability necromancy-enters)))

(defrule necromancy-enters-trigger
   (happened (id ?event) (action enter-battlefield) (object ?self))
   (permanent (id ?self) (card necromancy) (controller ?c) (left FALSE))
   =>
   (assert (trigger-pending (ability necromancy-enters) (source ?self) (controller ?c) (event ?event))))

(defrule necromancy-enters-targets
   (picking (id ?id) (ability necromancy-enters))
   (zone-card (id ?p) (zone graveyard) (types $? Creature $?))
   =>
   (assert (may-pick (for ?id) (object ?p))))

(defrule necromancy-enters
   (resolving (ability necromancy-enters) (source ?self) (controller ?c) (timestamp ?t))
   (target (object ?card))
   (permanent (id ?self) (left FALSE))
   =>
   (assert (effect (timestamp ?t) (duration always) (affects ?self) (operations layer 4 add-subtypes Aura)))
   (assert (todo (action move) (object ?card) (to battlefield) (controller ?c)))
   (assert (todo (action then) (ability necromancy-attach))))

; The note is what it can enchant from now on, and what goes when it does.
(defrule necromancy-attach
   (resolving (ability necromancy-attach) (source ?self))
   (did (action enter-battlefield) (object ?creature))
   =>
   (assert (note (name necromancy) (data ?self ?creature)))
   (assert (todo (action attach) (object ?self) (host ?creature))))

(defrule necromancy-can-enchant
   (picking (id ?id) (ability attach) (source ?self))
   (note (name necromancy) (data ?self ?creature))
   (permanent (id ?creature) (types $? Creature $?) (left FALSE))
   =>
   (assert (may-pick (for ?id) (object ?creature))))

(defrule necromancy-leaves-trigger
   (happened (id ?event) (from battlefield) (was ?self))
   (note (name necromancy) (data ?self ?creature))
   (permanent (id ?self) (controller ?c))
   =>
   (assert (trigger-pending (ability necromancy-leaves) (source ?self) (controller ?c) (event ?event) (about ?creature))))

(defrule necromancy-leaves
   (resolving (ability necromancy-leaves) (about ?creature))
   =>
   (assert (todo (action sacrifice) (object ?creature))))
