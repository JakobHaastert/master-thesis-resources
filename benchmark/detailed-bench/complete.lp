in(X) :- not out(X), arg(X).
out(X) :- not in(X), arg(X).

:- in(X), in(Y), att(X,Y).

defeated(X) :- in(Y), att(Y,X).

not_defended(X) :- att(Y,X), not defeated(Y).

:- in(X), not_defended(X).

:- out(X), not not_defended(X).
