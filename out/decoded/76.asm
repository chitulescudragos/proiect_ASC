.data
format:
    .asciz "Adresa de retur este cea a etichetei dupa_apel: %d\n"
.text
proc1:
    movl (%esp), %eax
    pushl %eax
    popl %edx
    ret
.globl main
main:
    pushl %ebp
    movl %esp, %ebp
    subl $8, %esp
    call proc1
dupa_apel:
    cmpl $dupa_apel, %edx
    sete %al
    movzbl %al, %eax
    subl $8, %esp
    pushl %eax
    pushl $format
    call printf
    xorl %eax, %eax
    leave
    ret
