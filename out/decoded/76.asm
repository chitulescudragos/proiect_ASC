.globl main
.data
L0:
    .asciz "Adresa de retur este cea a etichetei dupa_apel: %d\n"
.text
L1:
    movl (%esp), %eax
    pushl %eax
    popl %edx
    ret
main:
    pushl %ebp
    movl %esp, %ebp
    subl $8, %esp
    call L1
L2:
    cmpl $L2, %edx
    sete %al
    movzbl %al, %eax
    subl $8, %esp
    pushl %eax
    pushl $L0
    call printf
    xorl %eax, %eax
    leave
    ret
