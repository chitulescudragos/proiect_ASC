.text
.globl main, is_even, is_odd, ackermann
.hidden ackermann

is_even:
    pushl %ebp
    movl  %esp, %ebp
    pushl %ebx
    movl  8(%ebp), %ebx
    testl %ebx, %ebx
    jnz   even_recurse
    movl  $1, %eax
    jmp   even_done
even_recurse:
    leal  -1(%ebx), %eax
    pushl %eax
    call  is_odd
    addl  $4, %esp
even_done:
    popl  %ebx
    leave
    ret

is_odd:
    pushl %ebp
    movl  %esp, %ebp
    pushl %esi
    movl  8(%ebp), %esi
    testl %esi, %esi
    jnz   odd_recurse
    xorl  %eax, %eax
    jmp   odd_done
odd_recurse:
    leal  -1(%esi), %eax
    pushl %eax
    call  is_even
    addl  $4, %esp
odd_done:
    popl  %esi
    leave
    ret

ackermann:
    pushl %ebp
    movl  %esp, %ebp
    pushl %ebx
    pushl %esi
    pushl %edi

    movl  8(%ebp), %ebx
    movl  12(%ebp), %esi
    testl %ebx, %ebx
    jnz   ack_m_pos
    leal  1(%esi), %eax
    jmp   ack_done

ack_m_pos:
    testl %esi, %esi
    jnz   ack_both_pos
    leal  -1(%ebx), %edi
    pushl $1
    pushl %edi
    call  ackermann
    addl  $8, %esp
    jmp   ack_done

ack_both_pos:
    leal  -1(%esi), %edi
    pushl %edi
    pushl %ebx
    call  ackermann
    addl  $8, %esp
    leal  -1(%ebx), %edi
    pushl %eax
    pushl %edi
    call  ackermann
    addl  $8, %esp

ack_done:
    popl  %edi
    popl  %esi
    popl  %ebx
    leave
    ret

main:
    pushl %ebp
    movl  %esp, %ebp

    pushl $6
    call  is_even
    addl  $4, %esp
    movl  %eax, %ecx

    pushl $2
    pushl $2
    call  ackermann
    addl  $8, %esp
    addl  %ecx, %eax

    leave
    movl  $1, %eax
    xorl  %ebx, %ebx
    int   $0x80
