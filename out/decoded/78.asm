.globl main
.data
L0:
    .asciz "Valoarea locala: %d\n"
.text
L1:
    pushl %ebp
    movl %esp, %ebp
    subl $4, %esp
    movl $42, -4(%ebp)
    pushl $7
    movl -4(%ebp), %eax
    popl %edx
    movl %ebp, %esp
    popl %ebp
    ret
main:
    pushl %ebp
    movl %esp, %ebp
    subl $8, %esp
    call L1
    subl $8, %esp
    pushl %eax
    pushl $L0
    call printf
    xorl %eax, %eax
    leave
    ret
