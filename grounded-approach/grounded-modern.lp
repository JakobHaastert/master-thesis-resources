defeated(X) :- rArg(X), mAtt(Y,X), grounded(Y).
grounded(X) :- rArg(X), defeated(Y) : mAtt(Y,X).