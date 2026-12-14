.text
.globl main
main:
    movl $127, %eax
    addb $1, %al
dupa_127:
    movl $255, %eax
    addb $1, %al
rezultat:
    movl $1, %eax
    movl $0, %ebx
    int $0x80
