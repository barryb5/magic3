; oracle d270ecb1100e
; Tempt with Discovery
; Tempting offer — Search your library for a land card and put it onto the battlefield. Each opponent may search their library for a land card and put it onto the battlefield. For each opponent who searches a library this way, search your library for a land card and put it onto the battlefield. Then each player who searched a library this way shuffles.

; Nobody shuffles until every search is done.
(deffunction find-lands (?player ?count)
   (assert (todo (action search) (player ?player) (count ?count) (types Land) (to battlefield) (shuffle FALSE))))

(defrule tempt-with-discovery
   (resolving (ability spell) (card tempt-with-discovery) (controller ?c))
   =>
   (find-lands ?c 1)
   (assert (todo (action offer-each) (player ?c) (ability tempt-with-discovery-accepted)
                 (reason "Search your library for a land? The caster does too."))))

(defrule tempt-with-discovery-opponents
   (declare (salience 3))
   (resolving (ability tempt-with-discovery-accepted))
   (chosen (player ?opponent))
   =>
   (find-lands ?opponent 1))

(defrule tempt-with-discovery-you
   (declare (salience 2))
   (resolving (ability tempt-with-discovery-accepted) (controller ?c))
   (exists (chosen))
   =>
   (find-lands ?c (length$ (find-all-facts ((?f chosen)) TRUE))))

(defrule tempt-with-discovery-you-shuffle
   (declare (salience 1))
   (resolving (ability tempt-with-discovery-accepted) (controller ?c))
   =>
   (assert (todo (action shuffle) (player ?c))))

(defrule tempt-with-discovery-opponents-shuffle
   (resolving (ability tempt-with-discovery-accepted))
   (chosen (player ?opponent))
   =>
   (assert (todo (action shuffle) (player ?opponent))))
