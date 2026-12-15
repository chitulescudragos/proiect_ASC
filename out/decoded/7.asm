.globl main
.text
main:
    movl $0, %eax
    movb $1, %al
    movl %eax, %ebx
    movl $0, %eax
    movb $1, %ah
    movl $1, %eax
    movl $0, %ebx
    int $128
