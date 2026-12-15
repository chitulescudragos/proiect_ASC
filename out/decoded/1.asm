.globl main
.text
main:
    movl $127, %eax
    addb $1, %al
    movl $255, %eax
    addb $1, %al
    movl $1, %eax
    movl $0, %ebx
    int $128
