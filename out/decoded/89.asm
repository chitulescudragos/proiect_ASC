.data
number:
    .float 2.718281828
logResult:
    .space 4
format:
    .asciz "%.8f\n"
.text
.globl main
main:
    pushl %ebp
    movl %esp, %ebp
    subl $8, %esp
    flds number
    fstps (%esp)
    call logf
    fstps logResult
et_exit:
    flds logResult
    subl $16, %esp
    fstpl 4(%esp)
    movl $format, (%esp)
    call printf
    xorl %eax, %eax
    leave
    ret
