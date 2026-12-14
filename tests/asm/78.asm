.data
format: .asciz "Valoarea locala: %d\n"

.text
proc1:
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

.globl main
main:
    pushl %ebp
    movl %esp, %ebp
    subl $8, %esp
    call proc1

    subl $8, %esp
    pushl %eax
    pushl $format
    call printf
    xorl %eax, %eax
    leave
    ret
