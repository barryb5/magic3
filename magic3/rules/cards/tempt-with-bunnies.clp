; oracle 4633730f0119
; Tempt with Bunnies
; Tempting Offer — Draw a card and create a 1/1 white Rabbit creature token. Then each opponent may draw a card and create a 1/1 white Rabbit creature token. For each opponent who does, you draw a card and you create a 1/1 white Rabbit creature token.

(deffunction draw-and-make-rabbits (?player ?count)
   (assert (todo (action draw) (player ?player) (count ?count)))
   (assert (todo (action create-token) (player ?player) (count ?count) (name "Rabbit") (types Creature) (subtypes Rabbit)
                 (colors W) (power 1) (toughness 1))))

(defrule tempt-with-bunnies
   (resolving (ability spell) (card tempt-with-bunnies) (controller ?c))
   =>
   (draw-and-make-rabbits ?c 1)
   (assert (todo (action offer-each) (player ?c) (ability tempt-with-bunnies-accepted)
                 (reason "Draw a card and create a Rabbit? The caster does too."))))

(defrule tempt-with-bunnies-opponents
   (declare (salience 1))
   (resolving (ability tempt-with-bunnies-accepted))
   (chosen (player ?opponent))
   =>
   (draw-and-make-rabbits ?opponent 1))

(defrule tempt-with-bunnies-you
   (resolving (ability tempt-with-bunnies-accepted) (controller ?c))
   (exists (chosen))
   =>
   (draw-and-make-rabbits ?c (length$ (find-all-facts ((?f chosen)) TRUE))))
