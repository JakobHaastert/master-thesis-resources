in(X) :- arg(X), defeated(Y):att(Y,X).
defeated(X) :- arg(X), in(Y), att(Y,X).